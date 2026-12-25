
import json
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models.conversation import (
    Conversation,
)
from backend.app.models.conversation_message import (
    ConversationMessage,
)
from backend.app.models.user import User
from backend.app.schemas.conversation import (
    ConversationContext,
    ConversationCreate,
    ConversationHistoryResponse,
    ConversationListResponse,
    ConversationMessageResponse,
    ConversationResponse,
    ConversationUpdate,
    StoredMessage,
)

MAX_MESSAGE_BYTES = 262_144
MAX_CONTEXT_BYTES = 131_072
MAX_MESSAGES_PER_BATCH = 64
MAX_HISTORY_MESSAGES = 1000


class ConversationNotFoundError(ValueError):
    pass


class ConversationConflictError(ValueError):
    pass


class ConversationPayloadError(ValueError):
    pass


def get_owned_conversation(
    db: Session,
    user: User,
    conversation_id: UUID,
    *,
    lock: bool = False,
) -> Conversation:

    statement = select(Conversation).where(
        Conversation.id == conversation_id,
        Conversation.user_id == user.id,
    )

    if lock:
        statement = (
            statement
            .with_for_update()
            .execution_options(
                populate_existing=True,
            )
        )

    conversation = db.execute(
        statement,
    ).scalar_one_or_none()

    if conversation is None:
        raise ConversationNotFoundError(
            "Conversation not found"
        )

    return conversation


def require_active_conversation(
    conversation: Conversation,
) -> None:

    if conversation.status != "active":
        raise ConversationConflictError(
            "Conversation is archived"
        )


def validate_expected_version(
    conversation: Conversation,
    expected_version: int,
) -> None:

    if conversation.version != expected_version:
        raise ConversationConflictError(
            "Conversation changed. Refresh and retry."
        )


def validate_json_size(
    payload: dict,
    *,
    maximum_bytes: int,
) -> None:

    try:
        encoded = json.dumps(
            payload,
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")

    except (TypeError, ValueError) as exc:
        raise ConversationPayloadError(
            "Invalid JSON payload"
        ) from exc

    if len(encoded) > maximum_bytes:
        raise ConversationPayloadError(
            "Conversation payload is too large"
        )


def create_conversation(
    db: Session,
    user: User,
    request: ConversationCreate,
    *,
    commit: bool = True,
) -> ConversationResponse:

    try:
        conversation = Conversation(
            user_id=user.id,
            title=request.title,
            status="active",
            version=1,
            next_sequence=1,
            context=ConversationContext().model_dump(
                mode="json",
            ),
        )

        db.add(conversation)
        db.flush()
        db.refresh(conversation)

        response = ConversationResponse.model_validate(
            conversation,
        )

        if commit:
            db.commit()

        return response

    except Exception:
        db.rollback()
        raise


def list_conversations(
    db: Session,
    user: User,
    *,
    limit: int = 20,
    offset: int = 0,
    include_archived: bool = False,
) -> ConversationListResponse:

    if not 1 <= limit <= 100 or offset < 0:
        raise ConversationPayloadError(
            "Invalid pagination"
        )

    statement = select(Conversation).where(
        Conversation.user_id == user.id,
    )

    if not include_archived:
        statement = statement.where(
            Conversation.status == "active",
        )

    total = db.execute(
        select(func.count()).select_from(
            statement.subquery(),
        ),
    ).scalar_one()

    conversations = db.execute(
        statement
        .order_by(
            Conversation.updated_at.desc(),
            Conversation.id.asc(),
        )
        .limit(limit)
        .offset(offset),
    ).scalars().all()

    return ConversationListResponse(
        items=[
            ConversationResponse.model_validate(
                conversation,
            )
            for conversation in conversations
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


def load_conversation_context(
    db: Session,
    user: User,
    conversation_id: UUID,
) -> ConversationContext:

    conversation = get_owned_conversation(
        db,
        user,
        conversation_id,
    )

    return ConversationContext.model_validate(
        conversation.context,
    )


def load_conversation_messages(
    db: Session,
    user: User,
    conversation_id: UUID,
    *,
    limit: int = 100,
) -> list[ConversationMessage]:

    if not 1 <= limit <= MAX_HISTORY_MESSAGES:
        raise ConversationPayloadError(
            "Invalid history limit"
        )

    conversation = get_owned_conversation(
        db,
        user,
        conversation_id,
    )

    statement = (
        select(ConversationMessage)
        .where(
            ConversationMessage.conversation_id
            == conversation.id,
        )
        .order_by(
            ConversationMessage.sequence.desc(),
        )
        .limit(limit)
    )

    messages = db.execute(
        statement,
    ).scalars().all()

    return list(reversed(messages))


def get_conversation_history(
    db: Session,
    user: User,
    conversation_id: UUID,
    *,
    limit: int = 100,
) -> ConversationHistoryResponse:

    conversation = get_owned_conversation(
        db,
        user,
        conversation_id,
    )

    messages = load_conversation_messages(
        db,
        user,
        conversation_id,
        limit=limit,
    )

    return ConversationHistoryResponse(
        conversation=(
            ConversationResponse.model_validate(
                conversation,
            )
        ),
        messages=[
            ConversationMessageResponse.model_validate(
                message,
            )
            for message in messages
        ],
    )


def rename_conversation(
    db: Session,
    user: User,
    conversation_id: UUID,
    request: ConversationUpdate,
) -> ConversationResponse:

    try:
        conversation = get_owned_conversation(
            db,
            user,
            conversation_id,
            lock=True,
        )

        require_active_conversation(
            conversation,
        )

        conversation.title = request.title
        conversation.version += 1
        conversation.updated_at = datetime.now(UTC)

        db.flush()

        response = ConversationResponse.model_validate(
            conversation,
        )

        db.commit()

        return response

    except Exception:
        db.rollback()
        raise


def archive_conversation(
    db: Session,
    user: User,
    conversation_id: UUID,
) -> ConversationResponse:

    try:
        conversation = get_owned_conversation(
            db,
            user,
            conversation_id,
            lock=True,
        )

        if conversation.status != "archived":
            conversation.status = "archived"
            conversation.version += 1
            conversation.updated_at = datetime.now(UTC)

        db.flush()

        response = ConversationResponse.model_validate(
            conversation,
        )

        db.commit()

        return response

    except Exception:
        db.rollback()
        raise


def append_conversation_messages(
    db: Session,
    user: User,
    conversation_id: UUID,
    *,
    expected_version: int,
    messages: list[StoredMessage],
    context: ConversationContext | None = None,
) -> ConversationResponse:

    try:
        if not 1 <= len(messages) <= MAX_MESSAGES_PER_BATCH:
            raise ConversationPayloadError(
                "Invalid message batch size"
            )

        conversation = get_owned_conversation(
            db,
            user,
            conversation_id,
            lock=True,
        )

        require_active_conversation(
            conversation,
        )

        validate_expected_version(
            conversation,
            expected_version,
        )

        sequence = conversation.next_sequence

        for message in messages:
            validate_json_size(
                message.payload,
                maximum_bytes=MAX_MESSAGE_BYTES,
            )

            record = ConversationMessage(
                conversation_id=conversation.id,
                sequence=sequence,
                role=message.role,
                payload=message.payload,
            )

            db.add(record)
            sequence += 1

        if context is not None:
            context_payload = context.model_dump(
                mode="json",
            )

            validate_json_size(
                context_payload,
                maximum_bytes=MAX_CONTEXT_BYTES,
            )

            conversation.context = context_payload

        conversation.next_sequence = sequence
        conversation.version += 1
        conversation.updated_at = datetime.now(UTC)

        db.flush()

        response = ConversationResponse.model_validate(
            conversation,
        )

        db.commit()

        return response

    except Exception:
        db.rollback()
        raise
