
from collections.abc import Sequence
from uuid import UUID

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
)
from sqlalchemy.orm import Session

from backend.app.agent.message_codec import (
    read_public_message,
)
from backend.app.models import (
    ConversationMessage,
    User,
)
from backend.app.schemas.conversation import (
    StoredMessage,
)
from backend.app.services.conversation_service import (
    load_conversation_messages,
)

DEFAULT_HISTORY_TURNS = 12
DEFAULT_HISTORY_CHARACTERS = 24000
DEFAULT_HISTORY_ROWS = 100


def restore_conversation_history(
    records: Sequence[
        StoredMessage | ConversationMessage
    ],
    *,
    max_turns: int = DEFAULT_HISTORY_TURNS,
    max_chars: int = DEFAULT_HISTORY_CHARACTERS,
    secrets: tuple[str, ...] = (),
) -> list[BaseMessage]:
    """Restore only completed human-assistant turns."""

    if max_turns < 1:
        raise ValueError(
            "History turn limit must be positive"
        )

    if max_chars < 1:
        raise ValueError(
            "History character limit must be positive"
        )

    completed_turns: list[
        tuple[str, str]
    ] = []

    pending_human: str | None = None

    for record in records:
        content = read_public_message(
            record.role,
            record.payload,
            secrets=secrets,
        )

        if record.role == "human":
            pending_human = content
            continue

        if (
            record.role == "ai"
            and pending_human is not None
            and content is not None
        ):
            completed_turns.append(
                (
                    pending_human,
                    content,
                )
            )

            pending_human = None

    selected_turns: list[
        tuple[str, str]
    ] = []

    character_count = 0

    for human_text, ai_text in reversed(
        completed_turns
    ):
        turn_size = (
            len(human_text)
            + len(ai_text)
        )

        if len(selected_turns) >= max_turns:
            break

        if (
            character_count + turn_size
            > max_chars
        ):
            break

        selected_turns.append(
            (human_text, ai_text)
        )

        character_count += turn_size

    messages: list[BaseMessage] = []

    for human_text, ai_text in reversed(
        selected_turns
    ):
        messages.extend(
            [
                HumanMessage(
                    content=human_text
                ),
                AIMessage(
                    content=ai_text
                ),
            ]
        )

    return messages


def load_agent_history(
    db: Session,
    user: User,
    conversation_id: UUID,
    *,
    max_turns: int = DEFAULT_HISTORY_TURNS,
    max_chars: int = DEFAULT_HISTORY_CHARACTERS,
    secrets: tuple[str, ...] = (),
) -> list[BaseMessage]:
    """Load bounded history belonging to the current user."""

    records = load_conversation_messages(
        db,
        user,
        conversation_id,
        limit=DEFAULT_HISTORY_ROWS,
    )

    return restore_conversation_history(
        records,
        max_turns=max_turns,
        max_chars=max_chars,
        secrets=secrets,
    )
