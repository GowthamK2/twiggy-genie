
import pytest
from langchain_core.messages import (
    AIMessage,
    HumanMessage,
)

from backend.app.agent.history import (
    restore_conversation_history,
)
from backend.app.agent.message_codec import (
    encode_completed_turn,
    extract_public_text,
    read_public_message,
    sanitize_text,
)
from backend.app.schemas.conversation import (
    StoredMessage,
)


def make_message(role, content, **extra):
    return StoredMessage(
        role=role,
        payload={
            "type": role,
            "data": {
                "content": content,
                **extra,
            },
        },
    )


def make_turn(number):
    return encode_completed_turn(
        f"Question {number}",
        f"Answer {number}",
    )


def test_encode_completed_turn():
    records = encode_completed_turn(
        "Find vegetarian food",
        "Here are vegetarian dishes",
    )

    assert len(records) == 2
    assert records[0].role == "human"
    assert records[1].role == "ai"

    assert records[0].payload["data"][
        "content"
    ] == "Find vegetarian food"


@pytest.mark.parametrize(
    ("human", "assistant"),
    [
        ("", "Answer"),
        ("Question", ""),
        ("   ", "Answer"),
        ("Question", "   "),
    ],
)
def test_empty_turn_rejected(
    human,
    assistant,
):
    with pytest.raises(ValueError):
        encode_completed_turn(
            human,
            assistant,
        )


def test_known_secret_redacted():
    result = sanitize_text(
        "Token: private-test-secret",
        secrets=("private-test-secret",),
    )

    assert "private-test-secret" not in result
    assert "[REDACTED]" in result


def test_jwt_redacted():
    token = "eyJhbGciOiJIUzI1NiJ9.abc123.xyz789"

    assert token not in sanitize_text(token)


def test_bearer_token_redacted():
    result = sanitize_text(
        "Bearer sensitive-token"
    )

    assert "sensitive-token" not in result
    assert "[REDACTED]" in result


def test_password_redacted():
    result = sanitize_text(
        "password=secret-password"
    )

    assert "secret-password" not in result


def test_normal_food_text_preserved():
    message = (
        "Find spicy vegetarian food "
        "under Rs.300. No peanuts."
    )

    assert sanitize_text(message) == message


def test_reasoning_blocks_excluded():
    content = [
        {
            "type": "reasoning",
            "text": "Private reasoning",
        },
        {
            "type": "text",
            "text": "Public answer",
        },
    ]

    assert extract_public_text(
        content
    ) == "Public answer"


def test_provider_metadata_excluded():
    payload = {
        "data": {
            "content": "Public answer",
            "response_metadata": {
                "private": "sensitive data",
            },
        },
    }

    assert read_public_message(
        "ai",
        payload,
    ) == "Public answer"


def test_tool_call_message_excluded():
    payload = {
        "data": {
            "content": "Searching",
            "tool_calls": [
                {
                    "name": "search_restaurants",
                    "id": "call_1",
                    "args": {},
                },
            ],
        },
    }

    assert read_public_message(
        "ai",
        payload,
    ) is None


def test_tool_result_excluded():
    assert read_public_message(
        "tool",
        {
            "content": "Tool result",
        },
    ) is None


def test_system_message_excluded():
    assert read_public_message(
        "system",
        {
            "content": "System instructions",
        },
    ) is None


def test_restore_completed_turn():
    messages = restore_conversation_history(
        make_turn(1)
    )

    assert len(messages) == 2

    assert isinstance(
        messages[0],
        HumanMessage,
    )

    assert isinstance(
        messages[1],
        AIMessage,
    )

    assert messages[0].content == "Question 1"
    assert messages[1].content == "Answer 1"


def test_restore_chronological_order():
    records = [
        *make_turn(1),
        *make_turn(2),
        *make_turn(3),
    ]

    messages = restore_conversation_history(
        records
    )

    assert [
        message.content
        for message in messages
    ] == [
        "Question 1",
        "Answer 1",
        "Question 2",
        "Answer 2",
        "Question 3",
        "Answer 3",
    ]


def test_incomplete_turn_discarded():
    records = [
        *make_turn(1),
        make_message(
            "human",
            "Unfinished request",
        ),
    ]

    messages = restore_conversation_history(
        records
    )

    assert len(messages) == 2


def test_leading_orphan_message_discarded():
    records = [
        make_message(
            "ai",
            "Orphan assistant response",
        ),
        *make_turn(1),
    ]

    messages = restore_conversation_history(
        records
    )

    assert len(messages) == 2
    assert messages[0].content == "Question 1"


def test_intermediate_tool_messages_excluded():
    records = [
        make_message(
            "human",
            "Find vegetarian food",
        ),
        make_message(
            "ai",
            "",
            tool_calls=[
                {
                    "name": "search_restaurants",
                    "id": "call_1",
                },
            ],
        ),
        make_message(
            "tool",
            "Catalogue result",
        ),
        make_message(
            "ai",
            "Here are matching dishes",
        ),
    ]

    messages = restore_conversation_history(
        records
    )

    assert len(messages) == 2

    assert (
        messages[1].content
        == "Here are matching dishes"
    )


def test_recent_turn_limit():
    records = [
        *make_turn(1),
        *make_turn(2),
        *make_turn(3),
    ]

    messages = restore_conversation_history(
        records,
        max_turns=2,
    )

    assert len(messages) == 4

    assert messages[0].content == "Question 2"
    assert messages[-1].content == "Answer 3"


def test_character_budget_preserves_whole_turn():
    records = [
        *make_turn(1),
        *make_turn(2),
    ]

    messages = restore_conversation_history(
        records,
        max_chars=20,
    )

    assert len(messages) == 2

    assert messages[0].content == "Question 2"
    assert messages[1].content == "Answer 2"


def test_empty_history():
    assert restore_conversation_history(
        []
    ) == []


@pytest.mark.parametrize(
    ("max_turns", "max_chars"),
    [
        (0, 100),
        (-1, 100),
        (1, 0),
        (1, -1),
    ],
)
def test_invalid_history_limits(
    max_turns,
    max_chars,
):
    with pytest.raises(ValueError):
        restore_conversation_history(
            [],
            max_turns=max_turns,
            max_chars=max_chars,
        )


def test_secrets_removed_before_persistence():
    records = encode_completed_turn(
        "My token is test-private-key",
        "Received test-private-key",
        secrets=("test-private-key",),
    )

    for record in records:
        assert (
            "test-private-key"
            not in record.model_dump_json()
        )
