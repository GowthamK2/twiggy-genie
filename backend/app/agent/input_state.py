
from collections.abc import Sequence

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
)

from backend.app.agent.history import (
    restore_conversation_history,
)
from backend.app.agent.message_codec import (
    encode_completed_turn,
    sanitize_text,
)
from backend.app.agent.state import AgentState
from backend.app.schemas.conversation import StoredMessage

MAX_USER_MESSAGE_CHARS = 4000


def prepare_agent_history(
    history: Sequence[BaseMessage],
    *,
    secrets: tuple[str, ...] = (),
) -> list[BaseMessage]:
    """Validate and reconstruct provider-independent history."""

    if len(history) % 2 != 0:
        raise ValueError(
            "History must contain completed turns"
        )

    records: list[StoredMessage] = []

    for index in range(
        0,
        len(history),
        2,
    ):
        human = history[index]
        assistant = history[index + 1]

        if not isinstance(human, HumanMessage):
            raise TypeError(
                "Expected a human history message"
            )

        if not isinstance(assistant, AIMessage):
            raise TypeError(
                "Expected an assistant history message"
            )

        if (
            assistant.tool_calls
            or assistant.invalid_tool_calls
            or assistant.additional_kwargs.get(
                "tool_calls"
            )
            or assistant.additional_kwargs.get(
                "function_call"
            )
        ):
            raise ValueError(
                "Historical tool calls cannot be replayed"
            )

        if not (
            isinstance(human.content, str)
            and isinstance(assistant.content, str)
        ):
            raise TypeError(
                "History must contain plain text"
            )

        records.extend(
            encode_completed_turn(
                human.content,
                assistant.content,
                secrets=secrets,
            )
        )

    return restore_conversation_history(
        records,
        secrets=secrets,
    )


def build_initial_state(
    user_message: str,
    *,
    history: Sequence[BaseMessage] | None = None,
    secrets: tuple[str, ...] = (),
) -> AgentState:
    """Prepare a fresh agent execution with previous turns."""

    message = user_message.strip()

    if not message:
        raise ValueError(
            "User message cannot be empty"
        )

    if len(message) > MAX_USER_MESSAGE_CHARS:
        raise ValueError(
            "User message is too long"
        )

    message = sanitize_text(
        message,
        secrets=secrets,
    )

    previous_messages = prepare_agent_history(
        history or [],
        secrets=secrets,
    )

    return {
        "messages": [
            *previous_messages,
            HumanMessage(content=message),
        ],
        "iteration_count": 0,
        "tool_call_count": 0,
        "tool_traces": [],
        "final_response": "",
        "stop_reason": None,
    }
