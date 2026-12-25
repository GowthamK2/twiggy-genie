
from datetime import datetime
from math import ceil
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models import Order, User
from backend.app.schemas.order import (
    CancelOrderRequest,
    OrderListResponse,
    OrderResponse,
    OrderTrackingResponse,
)
from backend.app.services.cart_service import (
    lock_user,
)
from backend.app.services.checkout_service import (
    utc_now,
)
from backend.app.services.order_service import (
    OrderConflictError,
    get_owned_order,
)

STATUS_SEQUENCE = (
    "placed",
    "confirmed",
    "preparing",
    "out_for_delivery",
    "delivered",
)

TERMINAL_STATUSES = frozenset(
    {"delivered", "cancelled"}
)

CANCELLABLE_STATUSES = frozenset(
    {"placed", "confirmed"}
)

STATUS_MESSAGES = {
    "placed": "Your order has been placed.",
    "confirmed": "The restaurant confirmed your order.",
    "preparing": "Your food is being prepared.",
    "out_for_delivery": "Your order is on its way.",
    "delivered": "Your order has been delivered.",
    "cancelled": "Your order has been cancelled.",
}


def elapsed_seconds(
    order: Order,
    now: datetime,
) -> float:
    """Return non-negative elapsed delivery time."""

    return max(
        0.0,
        (now - order.created_at).total_seconds(),
    )


def calculate_order_status(
    order: Order,
    now: datetime | None = None,
) -> str:
    """Derive delivery status from elapsed time."""

    if order.status in TERMINAL_STATUSES:
        return order.status

    if order.status not in STATUS_SEQUENCE:
        raise OrderConflictError(
            "Invalid order status"
        )

    now = now or utc_now()

    if order.eta_minutes <= 0:
        return "delivered"

    duration_seconds = (
        order.eta_minutes * 60
    )

    progress = (
        elapsed_seconds(order, now)
        / duration_seconds
    )

    if progress >= 1.0:
        calculated = "delivered"

    elif progress >= 0.65:
        calculated = "out_for_delivery"

    elif progress >= 0.25:
        calculated = "preparing"

    elif progress >= 0.10:
        calculated = "confirmed"

    else:
        calculated = "placed"

    # Prevent status regression if the system
    # clock moves backwards.
    current_index = STATUS_SEQUENCE.index(
        order.status
    )

    calculated_index = STATUS_SEQUENCE.index(
        calculated
    )

    return STATUS_SEQUENCE[
        max(current_index, calculated_index)
    ]


def calculate_remaining_minutes(
    order: Order,
    now: datetime | None = None,
) -> int:
    """Calculate remaining delivery time."""

    now = now or utc_now()

    status = calculate_order_status(
        order,
        now,
    )

    if status in TERMINAL_STATUSES:
        return 0

    remaining_seconds = (
        order.eta_minutes * 60
        - elapsed_seconds(order, now)
    )

    return max(
        0,
        ceil(remaining_seconds / 60),
    )


def synchronize_order_status(
    order: Order,
    now: datetime | None = None,
) -> bool:
    """Advance the persisted order status.

    Returns True when the status changes.
    The caller owns the transaction.
    """

    now = now or utc_now()

    next_status = calculate_order_status(
        order,
        now,
    )

    if next_status == order.status:
        return False

    order.status = next_status
    order.updated_at = max(
        order.updated_at,
        now,
    )

    return True


def can_cancel_order(
    order: Order,
    now: datetime | None = None,
) -> bool:
    """Check the current cancellation window."""

    return (
        calculate_order_status(order, now)
        in CANCELLABLE_STATUSES
    )


def build_tracking_response(
    order: Order,
    now: datetime | None = None,
) -> OrderTrackingResponse:
    """Construct a typed tracking response."""

    now = now or utc_now()

    status = calculate_order_status(
        order,
        now,
    )

    return OrderTrackingResponse(
        order_id=order.id,
        status=status,
        eta_minutes=order.eta_minutes,
        remaining_minutes=(
            calculate_remaining_minutes(
                order,
                now,
            )
        ),
        created_at=order.created_at,
        updated_at=order.updated_at,
        cancellation_allowed=(
            status in CANCELLABLE_STATUSES
        ),
        message=STATUS_MESSAGES[status],
    )


def track_order(
    db: Session,
    user: User,
    order_id: UUID,
) -> OrderTrackingResponse:
    """Synchronize and return owned order tracking."""

    try:
        locked_user = lock_user(
            db,
            user,
        )

        order = get_owned_order(
            db=db,
            user=locked_user,
            order_id=order_id,
            lock=True,
        )

        now = utc_now()

        synchronize_order_status(
            order,
            now,
        )

        db.flush()

        response = build_tracking_response(
            order,
            now,
        )

        db.commit()

        return response

    except Exception:
        db.rollback()
        raise


def get_order_details(
    db: Session,
    user: User,
    order_id: UUID,
) -> OrderResponse:
    """Retrieve an owned order and its latest status."""

    try:
        locked_user = lock_user(
            db,
            user,
        )

        order = get_owned_order(
            db=db,
            user=locked_user,
            order_id=order_id,
            lock=True,
        )

        synchronize_order_status(order)

        db.flush()

        response = OrderResponse.model_validate(
            order
        )

        db.commit()

        return response

    except Exception:
        db.rollback()
        raise


def list_orders(
    db: Session,
    user: User,
    *,
    limit: int = 20,
    offset: int = 0,
) -> OrderListResponse:
    """Return paginated order history for one user."""

    if not 1 <= limit <= 100:
        raise ValueError(
            "Limit must be between 1 and 100"
        )

    if offset < 0:
        raise ValueError(
            "Offset must not be negative"
        )

    try:
        locked_user = lock_user(
            db,
            user,
        )

        total = db.scalar(
            select(func.count())
            .select_from(Order)
            .where(
                Order.user_id == locked_user.id
            )
        )

        statement = (
            select(Order)
            .where(
                Order.user_id == locked_user.id
            )
            .order_by(
                Order.created_at.desc(),
                Order.id.desc(),
            )
            .offset(offset)
            .limit(limit)
            .with_for_update()
            .execution_options(
                populate_existing=True
            )
        )

        orders = list(
            db.scalars(statement).all()
        )

        now = utc_now()

        for order in orders:
            synchronize_order_status(
                order,
                now,
            )

        db.flush()

        response = OrderListResponse(
            items=[
                OrderResponse.model_validate(
                    order
                )
                for order in orders
            ],
            total=total or 0,
            limit=limit,
            offset=offset,
        )

        db.commit()

        return response

    except Exception:
        db.rollback()
        raise


def cancel_order(
    db: Session,
    user: User,
    order_id: UUID,
    request: CancelOrderRequest,
) -> OrderResponse:
    """Cancel an eligible order owned by the user."""

    try:
        locked_user = lock_user(
            db,
            user,
        )

        order = get_owned_order(
            db=db,
            user=locked_user,
            order_id=order_id,
            lock=True,
        )

        now = utc_now()

        synchronize_order_status(
            order,
            now,
        )

        # Repeated cancellation returns the
        # existing cancelled order.
        if order.status == "cancelled":
            response = (
                OrderResponse.model_validate(
                    order
                )
            )

            db.commit()

            return response

        if not can_cancel_order(
            order,
            now,
        ):
            raise OrderConflictError(
                "Order can no longer be cancelled"
            )

        order.status = "cancelled"

        order.cancellation_reason = (
            request.reason
            or "Cancelled by user"
        )

        order.updated_at = max(
            order.updated_at,
            now,
        )

        db.flush()

        response = OrderResponse.model_validate(
            order
        )

        db.commit()

        return response

    except Exception:
        db.rollback()
        raise
