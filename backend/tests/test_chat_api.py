
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from google.genai.errors import ClientError as GeminiClientError
from groq import RateLimitError
from sqlalchemy.orm import Session

from backend.app.agent.input_state import build_initial_state
from backend.app.agent.preference_memory import apply_user_preferences
from backend.app.api.chat import classify_chat_failure
from backend.app.core.config import get_settings
from backend.app.db.session import engine, get_db
from backend.app.main import app
from backend.app.services import chat_service

CHAT = "/api/v1/chat"
CONVERSATIONS = "/api/v1/conversations"
SIGNUP = "/api/v1/auth/signup"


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
    response = client.post(
        SIGNUP,
        json={
            "email": f"chat-api-{uuid4().hex}@example.com",
            "full_name": "Chat API Test User",
            "password": "TwiggyTest@123",
            "diet": "nonveg",
            "allergens": [],
            "default_budget": None,
        },
    )

    assert response.status_code == 201, response.text

    return {
        "Authorization": (
            f"Bearer {response.json()['access_token']}"
        )
    }


@pytest.fixture
def headers(client):
    return register_user(client)


@pytest.fixture
def agent_calls(monkeypatch):
    calls = []

    async def fake_agent(
        access_token,
        user_message,
        *,
        history,
        context,
    ):
        calls.append(
            {
                "message": user_message,
                "history": history,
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


def send_message(
    client,
    headers,
    message,
    conversation_id=None,
):
    payload = {
        "message": message,
    }

    if conversation_id is not None:
        payload["conversation_id"] = (
            conversation_id
        )

    return client.post(
        CHAT,
        headers=headers,
        json=payload,
    )


def test_new_chat(
    client,
    headers,
    agent_calls,
):
    response = send_message(
        client,
        headers,
        "Find vegetarian food in Chennai",
    )

    assert response.status_code == 200

    body = response.json()

    assert body["conversation"]["version"] == 2

    assert (
        body["response"]
        == "Here are catalogue options."
    )

    assert (
        body["execution"]["stop_reason"]
        == "completed"
    )

    assert response.headers[
        "Cache-Control"
    ] == "no-store"

    assert len(agent_calls) == 1

    assert set(body) == {
        "order",
        "conversation",
        "response",
        "execution",
        "recommendations",
        "cart",
        "checkout_preview",
        "checkout_confirmation",
    }

    assert body["cart"] is None
    assert body["checkout_preview"] is None
    assert body["checkout_confirmation"] is None


def test_followup_with_existing_conversation(
    client,
    headers,
    agent_calls,
):
    first = send_message(
        client,
        headers,
        "Vegetarian food in Chennai "
        "under Rs.300. No peanuts.",
    )

    assert first.status_code == 200

    conversation_id = first.json()[
        "conversation"
    ]["id"]

    second = send_message(
        client,
        headers,
        "Show more options",
        conversation_id,
    )

    assert second.status_code == 200

    assert second.json()[
        "conversation"
    ]["id"] == conversation_id

    assert second.json()[
        "conversation"
    ]["version"] == 3

    assert len(agent_calls) == 2

    assert len(
        agent_calls[1]["history"]
    ) == 2

    assert (
        agent_calls[1]["context"]
        .restrictions.exclude_allergens
        == ["peanut"]
    )


def test_chat_history_is_persisted(
    client,
    headers,
    agent_calls,
):
    created = send_message(
        client,
        headers,
        "Find food in Chennai",
    )

    assert created.status_code == 200

    conversation_id = created.json()[
        "conversation"
    ]["id"]

    response = client.get(
        f"{CONVERSATIONS}/{conversation_id}",
        headers=headers,
    )

    assert response.status_code == 200

    messages = response.json()["messages"]

    assert len(messages) == 2

    assert [
        message["role"]
        for message in messages
    ] == ["human", "ai"]


def test_chat_appears_in_conversation_list(
    client,
    headers,
    agent_calls,
):
    created = send_message(
        client,
        headers,
        "Find food",
    )

    assert created.status_code == 200

    conversation_id = created.json()[
        "conversation"
    ]["id"]

    response = client.get(
        CONVERSATIONS,
        headers=headers,
    )

    assert response.status_code == 200

    assert any(
        item["id"] == conversation_id
        for item in response.json()["items"]
    )


def test_chat_requires_authentication(client):
    response = client.post(
        CHAT,
        json={"message": "Find food"},
    )

    assert response.status_code == 401


def test_invalid_bearer_rejected(client):
    response = client.post(
        CHAT,
        headers={
            "Authorization": "Bearer invalid-token",
        },
        json={"message": "Find food"},
    )

    assert response.status_code == 401


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"message": ""},
        {"message": "   "},
        {"message": "a" * 4001},
        {
            "message": "Find food",
            "conversation_id": "invalid",
        },
        {
            "message": "Find food",
            "user_id": str(uuid4()),
        },
        {
            "message": "Find food",
            "access_token": "injected-token",
        },
    ],
)
def test_invalid_chat_payload(
    client,
    headers,
    agent_calls,
    payload,
):
    response = client.post(
        CHAT,
        headers=headers,
        json=payload,
    )

    assert response.status_code == 422
    assert agent_calls == []


def test_cross_user_chat_rejected(
    client,
    headers,
    agent_calls,
):
    other_headers = register_user(client)

    created = send_message(
        client,
        headers,
        "Find food",
    )

    assert created.status_code == 200

    conversation_id = created.json()[
        "conversation"
    ]["id"]

    response = send_message(
        client,
        other_headers,
        "Access this conversation",
        conversation_id,
    )

    assert response.status_code == 404

    assert len(agent_calls) == 1


def test_missing_conversation(
    client,
    headers,
    agent_calls,
):
    response = send_message(
        client,
        headers,
        "Find food",
        str(uuid4()),
    )

    assert response.status_code == 404
    assert agent_calls == []


def test_archived_conversation_rejected(
    client,
    headers,
    agent_calls,
):
    created = send_message(
        client,
        headers,
        "Find food",
    )

    assert created.status_code == 200

    conversation_id = created.json()[
        "conversation"
    ]["id"]

    archived = client.post(
        f"{CONVERSATIONS}/{conversation_id}/archive",
        headers=headers,
    )

    assert archived.status_code == 200

    response = send_message(
        client,
        headers,
        "Show more",
        conversation_id,
    )

    assert response.status_code == 409

    assert len(agent_calls) == 1


def test_provider_timeout(
    client,
    headers,
    monkeypatch,
):
    async def failing_agent(*args, **kwargs):
        raise TimeoutError(
            "Sensitive upstream diagnostic"
        )

    monkeypatch.setattr(
        chat_service,
        "run_agent",
        failing_agent,
    )

    response = send_message(
        client,
        headers,
        "Find food",
    )

    assert response.status_code == 504

    assert (
        "Sensitive upstream diagnostic"
        not in response.text
    )

    conversations = client.get(
        CONVERSATIONS,
        headers=headers,
    )

    assert conversations.status_code == 200
    assert conversations.json()["total"] == 0


def test_incomplete_agent_response(
    client,
    headers,
    monkeypatch,
):
    async def invalid_agent(*args, **kwargs):
        return {
            "final_response": "",
        }

    monkeypatch.setattr(
        chat_service,
        "run_agent",
        invalid_agent,
    )

    response = send_message(
        client,
        headers,
        "Find food",
    )

    assert response.status_code == 502


def test_clarification_state_persisted(
    client,
    headers,
):
    first = send_message(
        client,
        headers,
        "I am allergic to sesame",
    )

    assert first.status_code == 200

    assert first.json()[
        "execution"
    ]["stop_reason"] == "clarification_required"

    conversation_id = first.json()[
        "conversation"
    ]["id"]

    second = send_message(
        client,
        headers,
        "Show anything",
        conversation_id,
    )

    assert second.status_code == 200

    assert second.json()[
        "execution"
    ]["stop_reason"] == "clarification_required"

def make_provider_rate_limit(provider):
    if provider == "groq":
        request = httpx.Request(
            "POST",
            "https://api.groq.com/openai/v1/chat/completions",
        )

        response = httpx.Response(
            429,
            request=request,
        )

        return RateLimitError(
            "Sensitive upstream diagnostic",
            response=response,
            body={
                "error": {
                    "message": "Sensitive upstream diagnostic",
                },
            },
        )

    return GeminiClientError(
        429,
        {
            "error": {
                "code": 429,
                "message": "Sensitive upstream diagnostic",
                "status": "RESOURCE_EXHAUSTED",
            },
        },
        None,
    )


@pytest.mark.parametrize(
    "provider",
    ["groq", "gemini"],
)
@pytest.mark.parametrize(
    "wrapped",
    [False, True],
)
def test_provider_rate_limit(
    client,
    headers,
    monkeypatch,
    provider,
    wrapped,
):
    async def failing_agent(*args, **kwargs):
        error = make_provider_rate_limit(
            provider
        )

        if wrapped:
            raise ExceptionGroup(
                "Outer MCP session",
                [
                    ExceptionGroup(
                        "Inner task group",
                        [error],
                    ),
                ],
            )

        raise error

    monkeypatch.setattr(
        chat_service,
        "run_agent",
        failing_agent,
    )

    response = send_message(
        client,
        headers,
        "Find food",
    )

    assert response.status_code == 503

    assert response.headers["Retry-After"] == "60"

    assert (
        response.headers["Cache-Control"]
        == "no-store"
    )

    assert (
        "Sensitive upstream diagnostic"
        not in response.text
    )

    conversations = client.get(
        CONVERSATIONS,
        headers=headers,
    )

    assert conversations.status_code == 200
    assert conversations.json()["total"] == 0


def test_rate_limited_followup_preserves_history(
    client,
    headers,
    agent_calls,
    monkeypatch,
):
    first = send_message(
        client,
        headers,
        "Find vegetarian food in Chennai",
    )

    assert first.status_code == 200

    conversation = first.json()["conversation"]
    conversation_id = conversation["id"]
    version = conversation["version"]

    before = client.get(
        f"{CONVERSATIONS}/{conversation_id}",
        headers=headers,
    )

    assert before.status_code == 200

    async def failing_agent(*args, **kwargs):
        raise ExceptionGroup(
            "MCP session",
            [
                ExceptionGroup(
                    "Provider failure",
                    [
                        make_provider_rate_limit(
                            "groq"
                        ),
                    ],
                ),
            ],
        )

    with monkeypatch.context() as patch:
        patch.setattr(
            chat_service,
            "run_agent",
            failing_agent,
        )

        failed = send_message(
            client,
            headers,
            "Show more options",
            conversation_id,
        )

        assert failed.status_code == 503

    after = client.get(
        f"{CONVERSATIONS}/{conversation_id}",
        headers=headers,
    )

    assert after.status_code == 200
    assert after.json() == before.json()

    recovered = send_message(
        client,
        headers,
        "Show more options",
        conversation_id,
    )

    assert recovered.status_code == 200

    assert (
        recovered.json()["conversation"]["version"]
        == version + 1
    )

    assert len(agent_calls) == 2


@pytest.mark.parametrize(
    ("error_type", "expected_status"),
    [
        (TimeoutError, 504),
        (httpx.ConnectError, 502),
    ],
)
def test_nested_upstream_failure(
    client,
    headers,
    monkeypatch,
    error_type,
    expected_status,
):
    async def failing_agent(*args, **kwargs):
        raise ExceptionGroup(
            "MCP session",
            [
                ExceptionGroup(
                    "Nested provider failure",
                    [
                        error_type(
                            "Sensitive upstream diagnostic"
                        ),
                    ],
                ),
            ],
        )

    monkeypatch.setattr(
        chat_service,
        "run_agent",
        failing_agent,
    )

    response = send_message(
        client,
        headers,
        "Find food",
    )

    assert response.status_code == expected_status

    assert (
        "Sensitive upstream diagnostic"
        not in response.text
    )


def test_unknown_group_failure_not_hidden():
    error = ExceptionGroup(
        "Mixed errors",
        [
            make_provider_rate_limit("groq"),
            RuntimeError("Unexpected programming error"),
        ],
    )

    assert classify_chat_failure(error) is None

def test_stale_discovery_version_rejected_before_agent(
    client,
    headers,
    agent_calls,
):
    first = send_message(
        client,
        headers,
        "Find vegetarian food",
    )

    assert first.status_code == 200

    conversation = first.json()["conversation"]

    response = client.post(
        "/api/v1/chat",
        headers=headers,
        json={
            "message": "Find more dishes",
            "conversation_id": conversation["id"],
            "expected_version": conversation["version"] - 1,
        },
    )

    assert response.status_code == 409
    assert len(agent_calls) == 1