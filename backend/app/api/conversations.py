
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from backend.app.schemas.conversation import (
    ConversationCreate,
    ConversationHistoryResponse,
    ConversationListResponse,
    ConversationResponse,
    ConversationUpdate,
)
from backend.app.security.dependencies import (
    CurrentUser,
    DatabaseSession,
)
from backend.app.services.conversation_service import (
    ConversationConflictError,
    ConversationNotFoundError,
    ConversationPayloadError,
    archive_conversation,
    create_conversation,
    get_conversation_history,
    list_conversations,
    rename_conversation,
)

router = APIRouter(
    prefix="/conversations",
    tags=["Conversations"],
)


@router.post(
    "",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_conversation_endpoint(
    request: ConversationCreate,
    db: DatabaseSession,
    user: CurrentUser,
) -> ConversationResponse:

    return create_conversation(
        db,
        user,
        request,
    )


@router.get(
    "",
    response_model=ConversationListResponse,
)
def list_conversations_endpoint(
    db: DatabaseSession,
    user: CurrentUser,
    limit: Annotated[
        int,
        Query(ge=1, le=100),
    ] = 20,
    offset: Annotated[
        int,
        Query(ge=0),
    ] = 0,
    include_archived: bool = False,
) -> ConversationListResponse:

    try:
        return list_conversations(
            db,
            user,
            limit=limit,
            offset=offset,
            include_archived=include_archived,
        )

    except ConversationPayloadError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get(
    "/{conversation_id}",
    response_model=ConversationHistoryResponse,
)
def get_conversation_endpoint(
    conversation_id: UUID,
    db: DatabaseSession,
    user: CurrentUser,
    limit: Annotated[
        int,
        Query(ge=1, le=100),
    ] = 100,
) -> ConversationHistoryResponse:

    try:
        history = get_conversation_history(
            db,
            user,
            conversation_id,
            limit=limit,
        )

        # Only expose human and final AI text.
        # Internal tool messages and provider metadata
        # must not be returned directly to clients.

        public_messages = []

        for message in history.messages:

            if message.role not in {"human", "ai"}:
                continue

            payload = message.payload

            # Support direct message payloads and
            # LangChain's type/data serialization.
            data = payload.get("data", payload)

            if not isinstance(data, dict):
                continue

            if message.role == "ai" and (
                data.get("tool_calls")
                or data.get("invalid_tool_calls")
                or data.get("additional_kwargs", {}).get(
                    "tool_calls"
                )
            ):
                continue

            content = data.get("content")

            if isinstance(content, list):
                content = "\n".join(
                    block
                    if isinstance(block, str)
                    else block["text"]
                    for block in content
                    if isinstance(block, str)
                    or (
                        isinstance(block, dict)
                        and block.get("type") == "text"
                        and isinstance(
                            block.get("text"),
                            str,
                        )
                    )
                )

            if not isinstance(content, str):
                continue

            if not content.strip():
                continue

            public_messages.append(
                message.model_copy(
                    update={
                        "payload": {
                            "content": content,
                        },
                    },
                )
            )

        return ConversationHistoryResponse(
            conversation=history.conversation,
            messages=public_messages,
        )

    except ConversationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        ) from exc

    except ConversationPayloadError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.patch(
    "/{conversation_id}",
    response_model=ConversationResponse,
)
def rename_conversation_endpoint(
    conversation_id: UUID,
    request: ConversationUpdate,
    db: DatabaseSession,
    user: CurrentUser,
) -> ConversationResponse:

    try:
        return rename_conversation(
            db,
            user,
            conversation_id,
            request,
        )

    except ConversationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        ) from exc

    except ConversationConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.post(
    "/{conversation_id}/archive",
    response_model=ConversationResponse,
)
def archive_conversation_endpoint(
    conversation_id: UUID,
    db: DatabaseSession,
    user: CurrentUser,
) -> ConversationResponse:

    try:
        return archive_conversation(
            db,
            user,
            conversation_id,
        )

    except ConversationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        ) from exc
