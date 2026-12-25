
from contextvars import ContextVar
from dataclasses import dataclass
from uuid import UUID

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from backend.app.db.session import SessionLocal
from backend.app.models import User
from backend.app.security.tokens import (
    TokenValidationError,
    decode_access_token,
)


@dataclass(frozen=True)
class MCPIdentity:
    user_id: UUID
    access_token: str


_current_identity: ContextVar[MCPIdentity | None] = (
    ContextVar(
        "mcp_current_identity",
        default=None,
    )
)


class MCPAuthenticationError(ValueError):
    """Raised when an MCP identity is unavailable."""


def get_mcp_identity() -> MCPIdentity:
    identity = _current_identity.get()

    if identity is None:
        raise MCPAuthenticationError(
            "Authenticated MCP identity required"
        )

    return identity


def authenticate_mcp_token(
    token: str,
) -> MCPIdentity:
    user_id = decode_access_token(token)

    with SessionLocal() as db:
        user = db.get(User, user_id)

        if user is None or not user.is_active:
            raise MCPAuthenticationError(
                "Invalid MCP identity"
            )

    return MCPIdentity(
        user_id=user_id,
        access_token=token,
    )


class MCPBearerAuthMiddleware:
    """Authenticate every MCP HTTP request."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def reject(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        response = JSONResponse(
            status_code=401,
            content={
                "error": {
                    "code": "UNAUTHORIZED",
                    "message": (
                        "Valid bearer authentication required"
                    ),
                }
            },
            headers={
                "WWW-Authenticate": "Bearer",
                "Cache-Control": "no-store",
            },
        )

        await response(scope, receive, send)

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        if scope["type"] != "http":
            await self.app(
                scope,
                receive,
                send,
            )
            return

        headers = Headers(scope=scope)

        authorization_values = headers.getlist(
            "authorization"
        )

        if len(authorization_values) != 1:
            await self.reject(
                scope,
                receive,
                send,
            )
            return

        parts = authorization_values[0].split()

        if (
            len(parts) != 2
            or parts[0].lower() != "bearer"
        ):
            await self.reject(
                scope,
                receive,
                send,
            )
            return

        token = parts[1]

        try:
            identity = await run_in_threadpool(
                authenticate_mcp_token,
                token,
            )

        except (
            TokenValidationError,
            MCPAuthenticationError,
        ):
            await self.reject(
                scope,
                receive,
                send,
            )
            return

        context_token = _current_identity.set(
            identity
        )

        try:
            await self.app(
                scope,
                receive,
                send,
            )

        finally:
            _current_identity.reset(
                context_token
            )
