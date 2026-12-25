
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.session import engine, get_db
from backend.app.main import app
from backend.app.models import (
    Conversation,
    ConversationMessage,
    User,
)
from backend.app.schemas.conversation import (
    ConversationContext,
    ConversationRestrictions,
    StoredMessage,
)
from backend.app.services.conversation_service import (
    ConversationConflictError,
    ConversationNotFoundError,
    ConversationPayloadError,
    append_conversation_messages,
    load_conversation_context,
    load_conversation_messages,
)

CONVERSATIONS = "/api/v1/conversations"
SIGNUP = "/api/v1/auth/signup"


# ==========================================================
# DATABASE AND API FIXTURES
# ==========================================================


@pytest.fixture
def db():
    settings = get_settings()

    assert settings.app_env in (
        "development",
        "testing",
    )

    assert settings.postgres_host in (
        "localhost",
        "127.0.0.1",
    )

    assert settings.postgres_db == "twiggy_genie"
    assert settings.postgres_port == 5433

    with engine.connect() as connection:
        transaction = connection.begin()

        session = Session(
            bind=connection,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
        )

        try:
            yield session

        finally:
            session.close()

            if transaction.is_active:
                transaction.rollback()


@pytest.fixture
def client(db):
    def override_get_db():
        yield db

    app.dependency_overrides[get_db] = (
        override_get_db
    )

    try:
        with TestClient(app) as test_client:
            yield test_client

    finally:
        app.dependency_overrides.pop(
            get_db,
            None,
        )


def register_user(client):
    email = (
        f"conversation-{uuid4().hex}@example.com"
    )

    response = client.post(
        SIGNUP,
        json={
            "email": email,
            "full_name": "Conversation Test User",
            "password": "TwiggyTest@123",
            "diet": "veg",
            "allergens": ["peanut"],
            "default_budget": "300.00",
        },
    )

    assert response.status_code == 201, response.text

    return {
        "email": email,
        "headers": {
            "Authorization": (
                f"Bearer "
                f"{response.json()['access_token']}"
            )
        },
    }


@pytest.fixture
def account(client):
    return register_user(client)


@pytest.fixture
def headers(account):
    return account["headers"]


@pytest.fixture
def user(db, account):
    return db.execute(
        select(User).where(
            User.email == account["email"]
        )
    ).scalar_one()


def create_conversation(
    client,
    headers,
    title="Food discovery",
):
    response = client.post(
        CONVERSATIONS,
        headers=headers,
        json={"title": title},
    )

    assert response.status_code == 201, response.text

    return response.json()


@pytest.fixture
def conversation(client, headers):
    return create_conversation(
        client,
        headers,
    )


def human_message(content="Find vegetarian food"):
    return StoredMessage(
        role="human",
        payload={"content": content},
    )


def ai_message(content="Here are suitable dishes"):
    return StoredMessage(
        role="ai",
        payload={"content": content},
    )


def get_history(client, headers, conversation_id):
    response = client.get(
        f"{CONVERSATIONS}/{conversation_id}",
        headers=headers,
    )

    assert response.status_code == 200, response.text

    return response.json()


# ==========================================================
# CONVERSATION LIFECYCLE
# ==========================================================


def test_create_conversation(
    client, headers, db, user
):
    data = create_conversation(
        client,
        headers,
        title="Chennai dinner",
    )

    assert data["title"] == "Chennai dinner"
    assert data["status"] == "active"
    assert data["version"] == 1

    stored = db.get(
        Conversation,
        UUID(data["id"]),
    )

    assert stored is not None
    assert stored.user_id == user.id
    assert stored.next_sequence == 1
    assert stored.context["city"] is None


def test_default_conversation_title(
    client, headers
):
    response = client.post(
        CONVERSATIONS,
        headers=headers,
        json={},
    )

    assert response.status_code == 201
    assert (
        response.json()["title"]
        == "New conversation"
    )


def test_list_owned_conversations(
    client, headers
):
    first = create_conversation(
        client,
        headers,
        title="Breakfast",
    )

    second = create_conversation(
        client,
        headers,
        title="Dinner",
    )

    response = client.get(
        CONVERSATIONS,
        headers=headers,
    )

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == 2

    assert {
        item["id"]
        for item in data["items"]
    } == {
        first["id"],
        second["id"],
    }


def test_empty_conversation_history(
    client, headers, conversation
):
    data = get_history(
        client,
        headers,
        conversation["id"],
    )

    assert (
        data["conversation"]["id"]
        == conversation["id"]
    )

    assert data["messages"] == []


def test_rename_conversation(
    client, headers, conversation
):
    response = client.patch(
        f"{CONVERSATIONS}/{conversation['id']}",
        headers=headers,
        json={"title": "Weekend dinner"},
    )

    assert response.status_code == 200

    data = response.json()

    assert data["title"] == "Weekend dinner"
    assert data["version"] == (
        conversation["version"] + 1
    )


def test_archive_conversation(
    client, headers, conversation
):
    response = client.post(
        f"{CONVERSATIONS}/"
        f"{conversation['id']}/archive",
        headers=headers,
    )

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "archived"
    assert data["version"] == (
        conversation["version"] + 1
    )

    active = client.get(
        CONVERSATIONS,
        headers=headers,
    )

    assert active.status_code == 200
    assert active.json()["total"] == 0

    archived = client.get(
        CONVERSATIONS,
        headers=headers,
        params={"include_archived": True},
    )

    assert archived.status_code == 200
    assert archived.json()["total"] == 1


def test_repeated_archive_is_idempotent(
    client, headers, conversation
):
    path = (
        f"{CONVERSATIONS}/"
        f"{conversation['id']}/archive"
    )

    first = client.post(
        path,
        headers=headers,
    )

    second = client.post(
        path,
        headers=headers,
    )

    assert first.status_code == 200
    assert second.status_code == 200

    assert (
        first.json()["version"]
        == second.json()["version"]
    )


def test_archived_conversation_cannot_be_renamed(
    client, headers, conversation
):
    conversation_id = conversation["id"]

    archived = client.post(
        f"{CONVERSATIONS}/{conversation_id}/archive",
        headers=headers,
    )

    assert archived.status_code == 200

    response = client.patch(
        f"{CONVERSATIONS}/{conversation_id}",
        headers=headers,
        json={"title": "Unexpected rename"},
    )

    assert response.status_code == 409


def test_conversation_pagination(
    client, headers
):
    for index in range(3):
        create_conversation(
            client,
            headers,
            title=f"Conversation {index}",
        )

    first = client.get(
        CONVERSATIONS,
        headers=headers,
        params={"limit": 2, "offset": 0},
    )

    second = client.get(
        CONVERSATIONS,
        headers=headers,
        params={"limit": 2, "offset": 2},
    )

    assert first.status_code == 200
    assert second.status_code == 200

    first_data = first.json()
    second_data = second.json()

    assert first_data["total"] == 3
    assert second_data["total"] == 3

    assert len(first_data["items"]) == 2
    assert len(second_data["items"]) == 1

    first_ids = {
        item["id"]
        for item in first_data["items"]
    }

    second_ids = {
        item["id"]
        for item in second_data["items"]
    }

    assert first_ids.isdisjoint(second_ids)


# ==========================================================
# AUTHENTICATION AND USER ISOLATION
# ==========================================================


@pytest.mark.parametrize(
    ("method", "suffix", "payload"),
    [
        ("POST", "", {"title": "Unauthorized"}),
        ("GET", "", None),
        ("GET", "/{id}", None),
        ("PATCH", "/{id}", {"title": "Unauthorized"}),
        ("POST", "/{id}/archive", None),
    ],
)
def test_authentication_required(
    client, method, suffix, payload
):
    path = CONVERSATIONS + suffix.format(
        id=uuid4()
    )

    kwargs = {}

    if payload is not None:
        kwargs["json"] = payload

    response = client.request(
        method,
        path,
        **kwargs,
    )

    assert response.status_code == 401


@pytest.mark.parametrize(
    ("method", "suffix", "payload"),
    [
        ("GET", "", None),
        ("PATCH", "", {"title": "Hijacked"}),
        ("POST", "/archive", None),
    ],
)
def test_cross_user_access_rejected(
    client,
    conversation,
    method,
    suffix,
    payload,
):
    other = register_user(client)

    path = (
        f"{CONVERSATIONS}/"
        f"{conversation['id']}{suffix}"
    )

    kwargs = {
        "headers": other["headers"],
    }

    if payload is not None:
        kwargs["json"] = payload

    response = client.request(
        method,
        path,
        **kwargs,
    )

    assert response.status_code == 404


def test_conversation_listing_isolation(
    client, headers, conversation
):
    other = register_user(client)

    other_conversation = create_conversation(
        client,
        other["headers"],
        title="Other user conversation",
    )

    first = client.get(
        CONVERSATIONS,
        headers=headers,
    )

    second = client.get(
        CONVERSATIONS,
        headers=other["headers"],
    )

    assert first.status_code == 200
    assert second.status_code == 200

    assert [
        item["id"]
        for item in first.json()["items"]
    ] == [conversation["id"]]

    assert [
        item["id"]
        for item in second.json()["items"]
    ] == [other_conversation["id"]]


def test_missing_conversation_returns_404(
    client, headers
):
    response = client.get(
        f"{CONVERSATIONS}/{uuid4()}",
        headers=headers,
    )

    assert response.status_code == 404


@pytest.mark.parametrize(
    "payload",
    [
        {"title": ""},
        {"title": "   "},
        {"title": "x" * 151},
        {"title": "Valid", "user_id": str(uuid4())},
        {"title": "Valid", "status": "archived"},
        {"title": "Valid", "context": {}},
        {"title": "Valid", "version": 100},
    ],
)
def test_invalid_conversation_payload(
    client, headers, payload
):
    response = client.post(
        CONVERSATIONS,
        headers=headers,
        json=payload,
    )

    assert response.status_code == 422


# ==========================================================
# ACTUAL POSTGRESQL MESSAGE PERSISTENCE
# ==========================================================


def test_ordered_message_persistence(
    db, user, conversation
):
    conversation_id = UUID(conversation["id"])

    updated = append_conversation_messages(
        db,
        user,
        conversation_id,
        expected_version=1,
        messages=[
            human_message("Find spicy food"),
            ai_message("Here are suitable options"),
        ],
    )

    db.expire_all()

    messages = load_conversation_messages(
        db,
        user,
        conversation_id,
    )

    assert updated.version == 2
    assert len(messages) == 2

    assert [
        message.sequence
        for message in messages
    ] == [1, 2]

    assert [
        message.role
        for message in messages
    ] == ["human", "ai"]

    assert (
        messages[0].payload["content"]
        == "Find spicy food"
    )

    stored = db.get(
        Conversation,
        conversation_id,
    )

    assert stored.next_sequence == 3


def test_multiple_message_batches(
    db, user, conversation
):
    conversation_id = UUID(conversation["id"])

    first = append_conversation_messages(
        db,
        user,
        conversation_id,
        expected_version=1,
        messages=[
            human_message("Find dinner"),
            ai_message("Found dinner options"),
        ],
    )

    second = append_conversation_messages(
        db,
        user,
        conversation_id,
        expected_version=first.version,
        messages=[
            human_message("Show cheaper options"),
            ai_message("Here are cheaper dishes"),
        ],
    )

    messages = load_conversation_messages(
        db,
        user,
        conversation_id,
    )

    assert second.version == 3

    assert [
        message.sequence
        for message in messages
    ] == [1, 2, 3, 4]


def test_structured_context_persistence(
    db, user, conversation
):
    conversation_id = UUID(conversation["id"])

    context = ConversationContext(
        city="Chennai",
        restrictions=ConversationRestrictions(
            diet="veg",
            exclude_allergens=["peanut"],
            max_total="300.00",
        ),
    )

    append_conversation_messages(
        db,
        user,
        conversation_id,
        expected_version=1,
        messages=[
            human_message(
                "Veg food under 300, no peanuts"
            )
        ],
        context=context,
    )

    db.expire_all()

    stored = load_conversation_context(
        db,
        user,
        conversation_id,
    )

    assert stored == context

    assert stored.model_dump(mode="json") == (
        context.model_dump(mode="json")
    )


def test_stale_version_rejected(
    db, user, conversation
):
    conversation_id = UUID(conversation["id"])

    append_conversation_messages(
        db,
        user,
        conversation_id,
        expected_version=1,
        messages=[human_message("First message")],
    )

    with pytest.raises(ConversationConflictError):
        append_conversation_messages(
            db,
            user,
            conversation_id,
            expected_version=1,
            messages=[
                human_message("Stale message")
            ],
        )

    messages = load_conversation_messages(
        db,
        user,
        conversation_id,
    )

    assert len(messages) == 1

    assert (
        messages[0].payload["content"]
        == "First message"
    )


def test_failed_batch_rolls_back(
    db, user, conversation
):
    conversation_id = UUID(conversation["id"])

    oversized = StoredMessage(
        role="ai",
        payload={
            "content": "x" * 300_000,
        },
    )

    with pytest.raises(ConversationPayloadError):
        append_conversation_messages(
            db,
            user,
            conversation_id,
            expected_version=1,
            messages=[
                human_message("Valid first message"),
                oversized,
            ],
        )

    db.expire_all()

    messages = load_conversation_messages(
        db,
        user,
        conversation_id,
    )

    stored = db.get(
        Conversation,
        conversation_id,
    )

    assert messages == []
    assert stored.version == 1
    assert stored.next_sequence == 1


def test_archived_conversation_write_rejected(
    db, user, client, headers, conversation
):
    conversation_id = UUID(conversation["id"])

    response = client.post(
        f"{CONVERSATIONS}/{conversation_id}/archive",
        headers=headers,
    )

    assert response.status_code == 200

    with pytest.raises(ConversationConflictError):
        append_conversation_messages(
            db,
            user,
            conversation_id,
            expected_version=response.json()["version"],
            messages=[
                human_message("Unexpected message")
            ],
        )

    assert load_conversation_messages(
        db,
        user,
        conversation_id,
    ) == []


def test_cross_user_message_persistence_rejected(
    db, client, conversation
):
    other = register_user(client)

    other_user = db.execute(
        select(User).where(
            User.email == other["email"]
        )
    ).scalar_one()

    conversation_id = UUID(conversation["id"])

    with pytest.raises(ConversationNotFoundError):
        append_conversation_messages(
            db,
            other_user,
            conversation_id,
            expected_version=1,
            messages=[
                human_message("Unauthorized write")
            ],
        )

    records = db.scalars(
        select(ConversationMessage).where(
            ConversationMessage.conversation_id
            == conversation_id
        )
    ).all()

    assert records == []


def test_history_returns_latest_messages_in_order(
    db, user, conversation
):
    conversation_id = UUID(conversation["id"])

    append_conversation_messages(
        db,
        user,
        conversation_id,
        expected_version=1,
        messages=[
            human_message(f"Message {index}")
            for index in range(1, 6)
        ],
    )

    messages = load_conversation_messages(
        db,
        user,
        conversation_id,
        limit=2,
    )

    assert [
        message.sequence
        for message in messages
    ] == [4, 5]


# ==========================================================
# PUBLIC HISTORY FILTERING
# ==========================================================


def test_internal_messages_and_metadata_hidden(
    db, user, client, headers, conversation
):
    conversation_id = UUID(conversation["id"])

    append_conversation_messages(
        db,
        user,
        conversation_id,
        expected_version=1,
        messages=[
            human_message("Find vegetarian food"),
            StoredMessage(
                role="ai",
                payload={
                    "content": "Searching catalogue",
                    "tool_calls": [
                        {
                            "name": "search_restaurants",
                            "args": {"diet": "veg"},
                            "id": "test-call-1",
                        }
                    ],
                },
            ),
            StoredMessage(
                role="tool",
                payload={
                    "content": "Internal catalogue data",
                    "tool_call_id": "test-call-1",
                },
            ),
            StoredMessage(
                role="ai",
                payload={
                    "content": "Found vegetarian options",
                    "response_metadata": {
                        "internal_marker": "hidden",
                    },
                },
            ),
        ],
    )

    history = get_history(
        client,
        headers,
        conversation_id,
    )

    messages = history["messages"]

    assert len(messages) == 2

    assert [
        message["role"]
        for message in messages
    ] == ["human", "ai"]

    assert messages[0]["payload"] == {
        "content": "Find vegetarian food",
    }

    assert messages[1]["payload"] == {
        "content": "Found vegetarian options",
    }

    assert "internal_marker" not in str(history)
    assert "test-call-1" not in str(history)
    assert "Internal catalogue data" not in str(history)


def test_langchain_serialized_message_filtering(
    db, user, client, headers, conversation
):
    conversation_id = UUID(conversation["id"])

    append_conversation_messages(
        db,
        user,
        conversation_id,
        expected_version=1,
        messages=[
            StoredMessage(
                role="human",
                payload={
                    "type": "human",
                    "data": {
                        "content": "Find lunch",
                        "additional_kwargs": {},
                    },
                },
            ),
            StoredMessage(
                role="ai",
                payload={
                    "type": "ai",
                    "data": {
                        "content": [
                            {
                                "type": "text",
                                "text": "Here are lunch options.",
                            },
                            {
                                "type": "reasoning",
                                "text": "Internal reasoning marker",
                            },
                        ],
                        "tool_calls": [],
                        "additional_kwargs": {},
                    },
                },
            ),
        ],
    )

    history = get_history(
        client,
        headers,
        conversation_id,
    )

    assert len(history["messages"]) == 2

    assert history["messages"][1]["payload"] == {
        "content": "Here are lunch options.",
    }

    assert "Internal reasoning marker" not in str(
        history
    )


def test_archived_history_remains_readable(
    db, user, client, headers, conversation
):
    conversation_id = UUID(conversation["id"])

    append_conversation_messages(
        db,
        user,
        conversation_id,
        expected_version=1,
        messages=[
            human_message("Find dinner"),
            ai_message("Dinner options found"),
        ],
    )

    response = client.post(
        f"{CONVERSATIONS}/{conversation_id}/archive",
        headers=headers,
    )

    assert response.status_code == 200

    history = get_history(
        client,
        headers,
        conversation_id,
    )

    assert (
        history["conversation"]["status"]
        == "archived"
    )

    assert len(history["messages"]) == 2
