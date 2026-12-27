
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials

from backend.app.api.checkout_errors import (
    execute_checkout_operation,
)
from backend.app.schemas.checkout import (
    PlaceOrderRequest,
)
from backend.app.schemas.confirmed_order import (
    ConfirmedOrderRequest,
    ConfirmedOrderResponse,
)
from backend.app.schemas.order import (
    CancelOrderRequest,
    OrderListResponse,
    OrderResponse,
    OrderTrackingResponse,
)
from backend.app.security.dependencies import (
    CurrentUser,
    DatabaseSession,
    bearer_scheme,
    unauthorized,
)
from backend.app.services.confirmed_order_service import (
    submit_confirmed_order,
)
from backend.app.services.order_event_service import stream_order_events
from backend.app.services.order_lifecycle_service import (
    cancel_order,
    get_order_details,
    list_orders,
    track_order,
)
from backend.app.services.order_service import (
    place_order,
)

router = APIRouter(
    prefix="/orders",
    tags=["Orders"],
)


@router.post(
    "",
    response_model=OrderResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_order(
    request: PlaceOrderRequest,
    db: DatabaseSession,
    user: CurrentUser,
) -> OrderResponse | JSONResponse:
    """Place an order using an approved confirmation."""

    return execute_checkout_operation(
        lambda: place_order(
            db,
            user,
            request,
        )
    )


@router.get(
    "",
    response_model=OrderListResponse,
)
def get_orders(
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
) -> OrderListResponse | JSONResponse:
    """Return the authenticated user's order history."""

    return execute_checkout_operation(
        lambda: list_orders(
            db,
            user,
            limit=limit,
            offset=offset,
        )
    )


@router.get("/events")
def order_events(
    db: DatabaseSession,
    user: CurrentUser,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
) -> StreamingResponse:
    """Stream authenticated order status changes."""

    if credentials is None:
        raise unauthorized()

    user_id = user.id
    token = credentials.credentials

    # Release the authentication read transaction.
    db.rollback()

    return StreamingResponse(
        stream_order_events(user_id, token),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-store",
            "X-Accel-Buffering": "no",
        },
    )


@router.get(
    "/{order_id}",
    response_model=OrderResponse,
)
def get_order(
    order_id: UUID,
    db: DatabaseSession,
    user: CurrentUser,
) -> OrderResponse | JSONResponse:
    """Retrieve one owned order."""

    return execute_checkout_operation(
        lambda: get_order_details(
            db,
            user,
            order_id,
        )
    )


@router.get(
    "/{order_id}/track",
    response_model=OrderTrackingResponse,
)
def get_order_tracking(
    order_id: UUID,
    db: DatabaseSession,
    user: CurrentUser,
) -> OrderTrackingResponse | JSONResponse:
    """Return the latest simulated delivery status."""

    return execute_checkout_operation(
        lambda: track_order(
            db,
            user,
            order_id,
        )
    )


@router.post(
    "/{order_id}/cancel",
    response_model=OrderResponse,
)
def cancel_existing_order(
    order_id: UUID,
    request: CancelOrderRequest,
    db: DatabaseSession,
    user: CurrentUser,
) -> OrderResponse | JSONResponse:
    """Cancel an eligible order owned by the user."""

    return execute_checkout_operation(
        lambda: cancel_order(
            db,
            user,
            order_id,
            request,
        )
    )


@router.post(
    "/confirmed",
    response_model=ConfirmedOrderResponse,
)
def submit_confirmed_checkout(
    request: ConfirmedOrderRequest,
    db: DatabaseSession,
    user: CurrentUser,
) -> ConfirmedOrderResponse | JSONResponse:
    """Submit an explicit order confirmation step."""

    return execute_checkout_operation(
        lambda: submit_confirmed_order(
            db,
            user,
            request,
        )
    )
