import asyncio
import json
import logging
from collections.abc import AsyncIterator
from uuid import UUID

from starlette.concurrency import run_in_threadpool

from backend.app.db.session import SessionLocal
from backend.app.models import User
from backend.app.security.tokens import (
    TokenValidationError,
    decode_access_token,
)
from backend.app.services.order_lifecycle_service import (
    STATUS_MESSAGES,
    TERMINAL_STATUSES,
    list_orders,
)

logger = logging.getLogger(__name__)


class OrderStreamAuthenticationError(ValueError):
    pass


def read_order_statuses(user_id: UUID, token: str) -> list[dict]:
    """Read current simulated statuses for the authenticated user."""

    try:
        authenticated_id = decode_access_token(token)
    except TokenValidationError as exc:
        raise OrderStreamAuthenticationError() from exc

    if authenticated_id != user_id:
        raise OrderStreamAuthenticationError()

    with SessionLocal() as db:
        user = db.get(User, user_id)

        if user is None or not user.is_active:
            raise OrderStreamAuthenticationError()

        orders = list_orders(db, user, limit=30)

        return [
            {
                "order_id": order.id,
                "status": order.status,
                "title": (
                    order.items[0].dish_name
                    if order.items else "Food order"
                ),
                "message": STATUS_MESSAGES[order.status],
                "updated_at": order.updated_at,
            }
            for order in orders.items
        ]


def encode_order_event(event: str, data: object) -> str:
    payload = json.dumps(data, default=str, ensure_ascii=True)
    return f"event: {event}\ndata: {payload}\n\n"


async def stream_order_events(
    user_id: UUID,
    token: str,
) -> AsyncIterator[str]:
    """Push status snapshots and changes over a bounded SSE stream."""

    previous: dict[str, str] | None = None

    try:
        for _ in range(30):
            snapshot = await run_in_threadpool(
                read_order_statuses,
                user_id,
                token,
            )

            current = {
                str(item["order_id"]): item["status"]
                for item in snapshot
            }

            if current != previous:
                yield encode_order_event("order_statuses", snapshot)
                previous = current
            else:
                yield ": heartbeat\n\n"

            if not any(
                item["status"] not in TERMINAL_STATUSES
                for item in snapshot
            ):
                yield encode_order_event("idle", {})
                return

            await asyncio.sleep(4)

    except OrderStreamAuthenticationError:
        yield encode_order_event(
            "error",
            {"status": 401, "message": "Authentication expired"},
        )

    except Exception:
        logger.exception("Order event stream failed")
        yield encode_order_event(
            "error",
            {"status": 503, "message": "Order updates unavailable"},
        )
