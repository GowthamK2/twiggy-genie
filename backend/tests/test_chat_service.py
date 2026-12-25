
import json
from uuid import uuid4

import pytest
from langchain_core.messages import ToolMessage
from sqlalchemy.orm import Session

from backend.app.agent.input_state import build_initial_state
from backend.app.agent.preference_memory import (
    apply_user_preferences,
)
from backend.app.core.config import get_settings
from backend.app.db.session import engine
from backend.app.models import User
from backend.app.schemas.conversation import (
    ChatRequest,
    ConversationCreate,
    ConversationUpdate,
)
from backend.app.security.passwords import hash_password
from backend.app.security.tokens import create_access_token
from backend.app.services import chat_service
from backend.app.services.conversation_service import (
    ConversationConflictError,
    ConversationNotFoundError,
    archive_conversation,
    create_conversation,
    get_owned_conversation,
    list_conversations,
    load_conversation_context,
    load_conversation_messages,
    rename_conversation,
)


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


def create_test_user(db):
    user = User(
        email=f"chat-{uuid4().hex}@example.com",
        full_name="Chat Test User",
        password_hash=hash_password(
            "TwiggyTest@123"
        ),
        diet="nonveg",
        allergens=[],
        default_budget=None,
        is_active=True,
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    return user


@pytest.fixture
def user(db):
    return create_test_user(db)


@pytest.fixture
def token(user):
    return create_access_token(user.id)


@pytest.fixture
def agent_calls(monkeypatch, db):
    calls = []

    async def fake_agent(
        access_token,
        user_message,
        *,
        history=None,
        context=None,
    ):
        assert not db.in_transaction()

        calls.append(
            {
                "message": user_message,
                "history": history or [],
                "context": context,
            }
        )

        state = build_initial_state(
            user_message,
            history=history,
        )

        state["conversation_context"] = (
            apply_user_preferences(
                context,
                user_message,
            )
        )

        state["iteration_count"] = 1

        state["stop_reason"] = "completed"

        state["final_response"] = (
            "Here are catalogue options."
        )

        return state

    monkeypatch.setattr(
        chat_service,
        "run_agent",
        fake_agent,
    )

    return calls


@pytest.mark.asyncio
async def test_chat_creates_conversation(
    db,
    user,
    token,
    agent_calls,
):
    response = await chat_service.process_chat(
        db,
        user,
        token,
        ChatRequest(
            message="Vegetarian food in Chennai"
        ),
    )

    assert response.conversation.version == 2

    records = load_conversation_messages(
        db,
        user,
        response.conversation.id,
    )

    assert [
        record.role
        for record in records
    ] == ["human", "ai"]

    assert len(agent_calls) == 1


@pytest.mark.asyncio
async def test_followup_restores_memory(
    db,
    user,
    token,
    agent_calls,
):
    first = await chat_service.process_chat(
        db,
        user,
        token,
        ChatRequest(
            message=(
                "Vegetarian food in Chennai "
                "under Rs.300. No peanuts."
            )
        ),
    )

    second = await chat_service.process_chat(
        db,
        user,
        token,
        ChatRequest(
            conversation_id=first.conversation.id,
            message="Show cheaper options",
        ),
    )

    assert second.conversation.id == first.conversation.id

    assert second.conversation.version == 3

    assert len(
        agent_calls[1]["history"]
    ) == 2

    context = load_conversation_context(
        db,
        user,
        first.conversation.id,
    )

    assert context.restrictions.diet == "veg"

    assert (
        context.restrictions.exclude_allergens
        == ["peanut"]
    )

    assert context.city == "Chennai"


@pytest.mark.asyncio
async def test_token_identity_mismatch(
    db,
    user,
    agent_calls,
):
    wrong_token = create_access_token(
        uuid4()
    )

    with pytest.raises(
        chat_service.ChatAuthenticationError
    ):
        await chat_service.process_chat(
            db,
            user,
            wrong_token,
            ChatRequest(message="Find food"),
        )

    assert agent_calls == []


@pytest.mark.asyncio
async def test_cross_user_conversation_rejected(
    db,
    user,
    token,
    agent_calls,
):
    other_user = create_test_user(db)

    conversation = create_conversation(
        db,
        other_user,
        ConversationCreate(),
    )

    with pytest.raises(
        ConversationNotFoundError
    ):
        await chat_service.process_chat(
            db,
            user,
            token,
            ChatRequest(
                conversation_id=conversation.id,
                message="Find food",
            ),
        )

    assert agent_calls == []


@pytest.mark.asyncio
async def test_archived_conversation_rejected(
    db,
    user,
    token,
    agent_calls,
):
    conversation = create_conversation(
        db,
        user,
        ConversationCreate(),
    )

    archive_conversation(
        db,
        user,
        conversation.id,
    )

    with pytest.raises(
        ConversationConflictError
    ):
        await chat_service.process_chat(
            db,
            user,
            token,
            ChatRequest(
                conversation_id=conversation.id,
                message="Find food",
            ),
        )

    assert agent_calls == []


@pytest.mark.asyncio
async def test_provider_failure_creates_no_conversation(
    db,
    user,
    token,
    monkeypatch,
):
    async def failing_agent(*args, **kwargs):
        raise RuntimeError(
            "Provider unavailable"
        )

    monkeypatch.setattr(
        chat_service,
        "run_agent",
        failing_agent,
    )

    with pytest.raises(RuntimeError):
        await chat_service.process_chat(
            db,
            user,
            token,
            ChatRequest(message="Find food"),
        )

    assert list_conversations(
        db,
        user,
    ).total == 0


@pytest.mark.asyncio
async def test_stale_agent_result_rejected(
    db,
    user,
    token,
    monkeypatch,
):
    conversation = create_conversation(
        db,
        user,
        ConversationCreate(),
    )

    async def conflicting_agent(
        access_token,
        user_message,
        *,
        history,
        context,
    ):
        rename_conversation(
            db,
            user,
            conversation.id,
            ConversationUpdate(
                title="Changed during execution"
            ),
        )

        state = build_initial_state(
            user_message,
            history=history,
        )

        state["conversation_context"] = context

        state["final_response"] = "Stale response"

        state["stop_reason"] = "completed"

        return state

    monkeypatch.setattr(
        chat_service,
        "run_agent",
        conflicting_agent,
    )

    with pytest.raises(
        ConversationConflictError
    ):
        await chat_service.process_chat(
            db,
            user,
            token,
            ChatRequest(
                conversation_id=conversation.id,
                message="Find food",
            ),
        )

    assert load_conversation_messages(
        db,
        user,
        conversation.id,
    ) == []

    saved = get_owned_conversation(
        db,
        user,
        conversation.id,
    )

    assert saved.title == "Changed during execution"


@pytest.mark.asyncio
async def test_failed_append_rolls_back_new_conversation(
    db,
    user,
    token,
    agent_calls,
    monkeypatch,
):
    def failing_append(*args, **kwargs):
        raise RuntimeError(
            "Simulated persistence failure"
        )

    monkeypatch.setattr(
        chat_service,
        "append_conversation_messages",
        failing_append,
    )

    with pytest.raises(RuntimeError):
        await chat_service.process_chat(
            db,
            user,
            token,
            ChatRequest(message="Find food"),
        )

    assert list_conversations(
        db,
        user,
    ).total == 0


@pytest.mark.asyncio
async def test_unresolved_clarification_blocks_followup(
    db,
    user,
    token,
    monkeypatch,
):
    calls = []

    async def clarification_agent(
        access_token,
        user_message,
        *,
        history,
        context,
    ):
        calls.append(user_message)

        state = build_initial_state(
            user_message,
            history=history,
        )

        state["conversation_context"] = context

        state["stop_reason"] = (
            "clarification_required"
        )

        state["final_response"] = (
            "Please clarify your allergies."
        )

        return state

    monkeypatch.setattr(
        chat_service,
        "run_agent",
        clarification_agent,
    )

    first = await chat_service.process_chat(
        db,
        user,
        token,
        ChatRequest(
            message="I am allergic to sesame"
        ),
    )

    context = load_conversation_context(
        db,
        user,
        first.conversation.id,
    )

    assert context.needs_clarification

    second = await chat_service.process_chat(
        db,
        user,
        token,
        ChatRequest(
            conversation_id=first.conversation.id,
            message="Show anything",
        ),
    )

    assert len(calls) == 1

    assert (
        second.execution.stop_reason
        == "clarification_required"
    )


@pytest.mark.asyncio
async def test_credentials_not_persisted(
    db,
    user,
    token,
    monkeypatch,
):
    async def fake_agent(
        access_token,
        user_message,
        *,
        history,
        context,
    ):
        state = build_initial_state(
            user_message,
            history=history,
        )

        state["conversation_context"] = context

        state["stop_reason"] = "completed"

        state["final_response"] = (
            f"Private token: {access_token}"
        )

        return state

    monkeypatch.setattr(
        chat_service,
        "run_agent",
        fake_agent,
    )

    response = await chat_service.process_chat(
        db,
        user,
        token,
        ChatRequest(
            message=f"My token is {token}"
        ),
    )

    records = load_conversation_messages(
        db,
        user,
        response.conversation.id,
    )

    assert token not in response.response

    for record in records:
        assert token not in json.dumps(
            record.payload
        )


@pytest.mark.asyncio
async def test_recommendations_come_from_tool_results(
    db,
    user,
    token,
    monkeypatch,
):
    async def recommendation_agent(
        access_token,
        user_message,
        *,
        history,
        context,
    ):
        state = build_initial_state(
            user_message,
            history=history,
        )

        state["conversation_context"] = context

        state["stop_reason"] = "completed"

        state["final_response"] = (
            "An invented dish D9999 and "
            "a catalogue dish."
        )

        state["messages"].append(
            ToolMessage(
                name="search_restaurants",
                tool_call_id="call_1",
                content=json.dumps(
                    {
                        "success": True,
                        "matching_dishes": {
                            "items": [
                                {
                                    "id": "D0001",
                                    "name": "Catalogue dish",
                                    "price": "150.00",
                                }
                            ]
                        },
                    }
                ),
            )
        )

        return state

    monkeypatch.setattr(
        chat_service,
        "run_agent",
        recommendation_agent,
    )

    response = await chat_service.process_chat(
        db,
        user,
        token,
        ChatRequest(message="Find food"),
    )

    assert len(response.recommendations) == 1

    assert (
        response.recommendations[0].dish_id
        == "D0001"
    )

    context = load_conversation_context(
        db,
        user,
        response.conversation.id,
    )

    assert (
        context.recent_recommendations
        == response.recommendations
    )
