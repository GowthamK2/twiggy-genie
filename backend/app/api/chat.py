import asyncio
import json
import logging
from contextlib import suppress
from typing import Annotated

import httpx
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Response,
)
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from google.genai.errors import APIError as GeminiAPIError
from groq import APIError as GroqAPIError
from mcp.shared.exceptions import McpError

from backend.app.agent.mcp_client import MCPClientError
from backend.app.agent.stream_events import (
    ChatEvent,
    chat_event_sink,
)
from backend.app.schemas.conversation import (
    ChatRequest,
    ChatResponse,
)
from backend.app.security.dependencies import (
    CurrentUser,
    DatabaseSession,
    bearer_scheme,
    unauthorized,
)
from backend.app.services.chat_service import (
    ChatAuthenticationError,
    ChatExecutionError,
    process_chat,
)
from backend.app.services.conversation_service import (
    ConversationConflictError,
    ConversationNotFoundError,
    ConversationPayloadError,
)

router = APIRouter(
    prefix="/chat",
    tags=["Chat"],
)

BearerCredentials = Annotated[
    HTTPAuthorizationCredentials | None,
    Depends(bearer_scheme),
]


def classify_chat_failure(
    exc: Exception,
) -> int | None:
    """Classify recognized upstream failures, including groups."""

    if isinstance(exc, ExceptionGroup):
        statuses = {
            classify_chat_failure(child)
            for child in exc.exceptions
        }

        # Never conceal an unexpected exception.
        if None in statuses:
            return None

        if len(statuses) == 1:
            return statuses.pop()

        return 502

    if isinstance(exc, GroqAPIError):
        if getattr(exc, "status_code", None) == 429:
            return 503

        return 502

    if isinstance(exc, GeminiAPIError):
        if getattr(exc, "code", None) == 429:
            return 503

        return 502

    # Handle a Gemini integration wrapper when its
    # explicit cause is a recognized provider error.
    if (
        type(exc).__module__.startswith(
            "langchain_google_genai."
        )
        and isinstance(
            exc.__cause__,
            GeminiAPIError,
        )
    ):
        return classify_chat_failure(
            exc.__cause__
        )

    if isinstance(
        exc,
        (TimeoutError, httpx.TimeoutException),
    ):
        return 504

    if isinstance(
        exc,
        (
            ChatExecutionError,
            MCPClientError,
            McpError,
            httpx.HTTPError,
        ),
    ):
        return 502

    return None


def build_upstream_http_error(
    status_code: int,
) -> HTTPException:
    """Return a sanitized upstream error response."""

    headers = {
        "Cache-Control": "no-store",
    }

    if status_code == 503:
        headers["Retry-After"] = "60"

        detail = (
            "The assistant is temporarily rate limited. "
            "Please try again later."
        )

    elif status_code == 504:
        detail = (
            "The assistant request timed out. "
            "Please try again."
        )

    else:
        detail = (
            "The assistant is temporarily unavailable. "
            "Please try again."
        )

    return HTTPException(
        status_code=status_code,
        detail=detail,
        headers=headers,
    )


@router.post(
    "",
    response_model=ChatResponse,
)
async def send_chat_message(
    request: ChatRequest,
    response: Response,
    db: DatabaseSession,
    user: CurrentUser,
    credentials: BearerCredentials,
) -> ChatResponse:
    """Execute a persistent authenticated chat turn."""

    if credentials is None:
        raise unauthorized()

    try:
        result = await process_chat(
            db,
            user,
            credentials.credentials,
            request,
        )

    except ChatAuthenticationError as exc:
        raise unauthorized() from exc

    except ConversationNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found",
        ) from exc

    except ConversationConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc

    except ConversationPayloadError as exc:
        raise HTTPException(
            status_code=400,
            detail="Invalid conversation payload",
        ) from exc

    except Exception as exc:
        status_code = classify_chat_failure(exc)

        if status_code is None:
            raise

        raise build_upstream_http_error(
            status_code
        ) from None

    response.headers["Cache-Control"] = "no-store"

    return result

@router.post("/stream")
async def stream_chat_message(
    request: ChatRequest,
    db: DatabaseSession,
    user: CurrentUser,
    credentials: BearerCredentials,
) -> StreamingResponse:
    """Stream authenticated chat execution events."""

    if credentials is None:
        raise unauthorized()

    async def events():
        queue: asyncio.Queue[ChatEvent] = asyncio.Queue()

        async def execute():
            sink_token = chat_event_sink.set(
                queue.put_nowait
            )

            try:
                result = await send_chat_message(
                    request,
                    Response(),
                    db,
                    user,
                    credentials,
                )

            except HTTPException as exc:
                queue.put_nowait(
                    (
                        "error",
                        {
                            "status": exc.status_code,
                            "message": str(exc.detail),
                        },
                    )
                )

            except Exception as exc: # noqa: BLE001
                logging.getLogger(__name__).error(
                    "Streaming chat failed: %s",
                    type(exc).__name__,
                )

                queue.put_nowait(
                    (
                        "error",
                        {
                            "status": 500,
                            "message": (
                                "The assistant encountered an error. "
                                "Check your conversation before retrying."
                            ),
                        },
                    )
                )

            else:
                # Stream only the verified, persisted public reply.
                for start in range(
                    0, len(result.response), 160
                ):
                    queue.put_nowait(
                        (
                            "message_delta",
                            {
                                "text": result.response[
                                    start:start + 160
                                ]
                            },
                        )
                    )

                queue.put_nowait(
                    (
                        "final",
                        result.model_dump(mode="json"),
                    )
                )

            finally:
                chat_event_sink.reset(sink_token)

        task = asyncio.create_task(execute())

        try:
            yield 'event: status\ndata: {"phase":"started"}\n\n'

            while True:
                try:
                    event, data = await asyncio.wait_for(
                        queue.get(),
                        timeout=10,
                    )

                except TimeoutError:
                    yield ": keep-alive\n\n"
                    continue

                content = json.dumps(
                    data,
                    ensure_ascii=False,
                )

                yield f"event: {event}\ndata: {content}\n\n"

                if event in {"final", "error"}:
                    break

        finally:
            if not task.done():
                task.cancel()

            with suppress(asyncio.CancelledError):
                await task

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-store",
            "X-Accel-Buffering": "no",
        },
    )