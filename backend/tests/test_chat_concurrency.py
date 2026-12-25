import asyncio
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from backend.app.agent.input_state import build_initial_state
from backend.app.core.config import get_settings
from backend.app.db.session import SessionLocal
from backend.app.main import app
from backend.app.models import (
    Conversation,
    ConversationMessage,
    User,
)
from backend.app.schemas.conversation import ConversationContext
from backend.app.services import chat_service

CHAT = "/api/v1/chat"
SIGNUP = "/api/v1/auth/signup"


def verify_test_environment():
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


@pytest.mark.parametrize(
    "same_conversation",
    [True, False],
    ids=[
        "same-conversation-conflict",
        "different-conversations-independent",
    ],
)
def test_concurrent_chat_turns(
    monkeypatch,
    same_conversation,
):
    verify_test_environment()

    email = (
        f"chat-concurrency-{uuid4().hex}@example.com"
    )

    arrivals = 0
    gate = None

    async def fake_agent(
        access_token,
        user_message,
        *,
        history=None,
        context=None,
    ):
        nonlocal arrivals, gate

        if user_message.startswith("Concurrent"):
            if gate is None:
                gate = asyncio.Event()

            arrivals += 1

            if arrivals == 2:
                gate.set()

            await asyncio.wait_for(
                gate.wait(),
                timeout=10,
            )

        result = build_initial_state(
            user_message,
            history=history,
            secrets=(access_token,),
        )

        result["conversation_context"] = (
            context or ConversationContext()
        )

        result["final_response"] = (
            f"Response: {user_message}"
        )

        result["iteration_count"] = 1
        result["tool_call_count"] = 0
        result["stop_reason"] = "completed"

        return result

    monkeypatch.setattr(
        chat_service,
        "run_agent",
        fake_agent,
    )

    try:
        with TestClient(app) as client:
            signup = client.post(
                SIGNUP,
                json={
                    "email": email,
                    "full_name": "Chat Concurrency Test",
                    "password": "TwiggyConcurrency@123",
                    "diet": "nonveg",
                    "allergens": [],
                    "default_budget": None,
                },
            )

            assert signup.status_code == 201

            headers = {
                "Authorization": (
                    f"Bearer {signup.json()['access_token']}"
                ),
            }

            initial = client.post(
                CHAT,
                headers=headers,
                json={
                    "message": "Initial conversation A",
                },
            )

            assert initial.status_code == 200

            first_id = initial.json()[
                "conversation"
            ]["id"]

            if same_conversation:
                second_id = first_id

            else:
                another = client.post(
                    CHAT,
                    headers=headers,
                    json={
                        "message": "Initial conversation B",
                    },
                )

                assert another.status_code == 200

                second_id = another.json()[
                    "conversation"
                ]["id"]

                assert second_id != first_id

            requests = [
                {
                    "conversation_id": first_id,
                    "message": "Concurrent message A",
                },
                {
                    "conversation_id": second_id,
                    "message": "Concurrent message B",
                },
            ]

            with ThreadPoolExecutor(
                max_workers=2,
            ) as executor:

                futures = [
                    executor.submit(
                        client.post,
                        CHAT,
                        headers=headers,
                        json=payload,
                    )
                    for payload in requests
                ]

                responses = [
                    future.result(timeout=20)
                    for future in futures
                ]

            assert arrivals == 2

            expected = (
                [200, 409]
                if same_conversation
                else [200, 200]
            )

            assert sorted(
                response.status_code
                for response in responses
            ) == expected

            successful_messages = {
                payload["conversation_id"]: payload["message"]
                for payload, response in zip(
                    requests,
                    responses,
                    strict=True,
                )
                if response.status_code == 200
            }

            with SessionLocal() as db:
                for conversation_id in {
                    first_id,
                    second_id,
                }:
                    conversation = db.get(
                        Conversation,
                        UUID(conversation_id),
                    )

                    assert conversation is not None
                    assert conversation.version == 3
                    assert conversation.next_sequence == 5

                    messages = db.scalars(
                        select(ConversationMessage)
                        .where(
                            ConversationMessage.conversation_id
                            == conversation.id
                        )
                        .order_by(
                            ConversationMessage.sequence
                        )
                    ).all()

                    assert len(messages) == 4

                    assert [
                        message.sequence
                        for message in messages
                    ] == [1, 2, 3, 4]

                    assert [
                        message.role
                        for message in messages
                    ] == [
                        "human",
                        "ai",
                        "human",
                        "ai",
                    ]

                    winning_message = successful_messages[
                        conversation_id
                    ]

                    assert messages[2].payload[
                        "data"
                    ]["content"] == winning_message

                    assert messages[3].payload[
                        "data"
                    ]["content"] == (
                        f"Response: {winning_message}"
                    )

    finally:
        with SessionLocal() as db:
            db.execute(
                delete(User).where(
                    User.email == email
                )
            )

            db.commit()

            assert db.scalar(
                select(User.id).where(
                    User.email == email
                )
            ) is None