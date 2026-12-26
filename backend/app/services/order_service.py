
from copy import deepcopy
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import (
    Cart,
    Order,
    OrderConfirmation,
    OrderItem,
    User,
)
from backend.app.schemas.checkout import (
    PlaceOrderRequest,
)
from backend.app.schemas.order import (
    OrderResponse,
)
from backend.app.services.cart_service import (
    lock_user,
    revoke_cart_confirmations,
)
from backend.app.services.checkout_service import (
    ConfirmationStateError,
    get_owned_confirmation,
    utc_now,
    validate_confirmation_snapshot,
    validate_confirmation_state,
)
from backend.app.services.checkout_snapshot import (
    CheckoutSnapshot,
    build_checkout_snapshot,
)


class OrderNotFoundError(ValueError):
    """Order does not exist or is not owned."""


class OrderConflictError(ValueError):
    """Order placement conflicts with current state."""


def get_owned_order(
    db: Session,
    user: User,
    order_id: UUID,
    *,
    lock: bool = False,
) -> Order:
    """Retrieve an order belonging to the user."""

    statement = (
        select(Order)
        .where(
            Order.id == order_id,
            Order.user_id == user.id,
        )
        .execution_options(
            populate_existing=True
        )
    )

    if lock:
        statement = statement.with_for_update()

    order = db.scalars(
        statement
    ).one_or_none()

    if order is None:
        raise OrderNotFoundError(
            "Order not found"
        )

    return order


def ensure_order_not_created(
    db: Session,
    confirmation: OrderConfirmation,
) -> None:
    """Reject an already ordered cart or confirmation."""

    statement = select(Order.id).where(
        (Order.cart_id == confirmation.cart_id)
        | (
            Order.confirmation_id
            == confirmation.id
        )
    )

    existing_order_id = db.scalars(
        statement
    ).first()

    if existing_order_id is not None:
        raise OrderConflictError(
            "An order already exists "
            "for this cart or confirmation"
        )


def get_checkout_cart(
    db: Session,
    snapshot: CheckoutSnapshot,
) -> Cart:
    """Retrieve the exact active cart being ordered."""

    statement = (
        select(Cart)
        .where(
            Cart.id == snapshot.cart_id,
            Cart.user_id == snapshot.user_id,
        )
        .with_for_update()
        .execution_options(
            populate_existing=True
        )
    )

    cart = db.scalars(
        statement
    ).one_or_none()

    if cart is None:
        raise OrderConflictError(
            "Checkout cart not found"
        )

    if cart.status != "active":
        raise OrderConflictError(
            "Cart is no longer active"
        )

    if cart.version != snapshot.cart_version:
        raise OrderConflictError(
            "Cart version changed"
        )

    return cart


def create_order_record(
    db: Session,
    snapshot: CheckoutSnapshot,
    confirmation: OrderConfirmation,
) -> Order:
    """Create the order header without committing."""

    now = utc_now()

    order = Order(
        user_id=snapshot.user_id,
        cart_id=snapshot.cart_id,
        confirmation_id=confirmation.id,
        status="placed",
        subtotal=snapshot.subtotal,
        delivery_fee=snapshot.delivery_fee,
        total_amount=snapshot.total_amount,
        delivery_address=deepcopy(
            snapshot.delivery_address.model_dump(
                mode="json"
            )
        ),
        eta_minutes=snapshot.eta_minutes,
        cancellation_reason=None,
        created_at=now,
        updated_at=now,
    )

    db.add(order)
    db.flush()

    return order


def build_order_items(
    order: Order,
    snapshot: CheckoutSnapshot,
) -> list[OrderItem]:
    """Build historical item records from the snapshot."""

    items = []

    for item in snapshot.payload["items"]:
        order_item = OrderItem(
            order_id=order.id,
            dish_id=item["dish_id"],
            restaurant_id=item["restaurant_id"],
            dish_name=item["dish_name"],
            restaurant_name=item["restaurant_name"],
            quantity=item["quantity"],
            unit_price=Decimal(
                item["unit_price"]
            ),
            line_total=Decimal(
                item["line_total"]
            ),
            dish_snapshot=deepcopy(item),
        )

        items.append(order_item)

    if not items:
        raise OrderConflictError(
            "Cannot create an empty order"
        )

    return items


def validate_order_totals(
    order: Order,
    items: list[OrderItem],
) -> None:
    """Check consistency before committing the order."""

    if not items:
        raise OrderConflictError(
            "Order must contain at least one item"
        )

    subtotal = Decimal("0.00")

    seen_dishes: set[str] = set()

    for item in items:
        if item.dish_id in seen_dishes:
            raise OrderConflictError(
                "Duplicate order item"
            )

        seen_dishes.add(item.dish_id)

        if not 1 <= item.quantity <= 99:
            raise OrderConflictError(
                "Invalid order item quantity"
            )

        if (
            not item.unit_price.is_finite()
            or item.unit_price < 0
            or not item.line_total.is_finite()
            or item.line_total < 0
        ):
            raise OrderConflictError(
                "Invalid order item amount"
            )

        expected_line_total = (
            item.unit_price * item.quantity
        )

        if item.line_total != expected_line_total:
            raise OrderConflictError(
                "Order item total mismatch"
            )

        subtotal += item.line_total

    for amount in (
        order.subtotal,
        order.delivery_fee,
        order.total_amount,
    ):
        if not amount.is_finite() or amount < 0:
            raise OrderConflictError(
                "Invalid order amount"
            )

    if subtotal != order.subtotal:
        raise OrderConflictError(
            "Order subtotal mismatch"
        )

    if (
        order.subtotal + order.delivery_fee
        != order.total_amount
    ):
        raise OrderConflictError(
            "Order total mismatch"
        )


def consume_confirmation(
    confirmation: OrderConfirmation,
) -> None:
    """Transition an approved confirmation to consumed."""

    validate_confirmation_state(
        confirmation,
        require_approved=True,
    )

    now = utc_now()

    if confirmation.expires_at <= now:
        raise ConfirmationStateError(
            "Confirmation expired before placement"
        )

    confirmation.status = "consumed"
    confirmation.consumed_at = now


def mark_cart_ordered(
    cart: Cart,
) -> None:
    """Close the active cart after successful placement."""

    if cart.status != "active":
        raise OrderConflictError(
            "Cart is no longer active"
        )

    cart.status = "ordered"
    cart.version += 1


def place_order(
    db: Session,
    user: User,
    request: PlaceOrderRequest,
    *,
    commit: bool = True,
) -> OrderResponse:
    """Create an order in a single atomic transaction."""

    try:
        # Serialize commerce operations for this user.
        locked_user = lock_user(
            db,
            user,
        )

        # Retrieve and lock the owned confirmation.
        confirmation = get_owned_confirmation(
            db=db,
            user=locked_user,
            confirmation_id=(
                request.confirmation_id
            ),
            lock=True,
        )

        # Pending, expired, revoked and consumed
        # confirmations cannot authorize an order.
        validate_confirmation_state(
            confirmation,
            require_approved=True,
        )

        ensure_order_not_created(
            db,
            confirmation,
        )

        # Recalculate the authoritative checkout.
        snapshot = build_checkout_snapshot(
            db=db,
            user=locked_user,
            address_id=confirmation.address_id,
        )

        # Detect any change since preview.
        validate_confirmation_snapshot(
            confirmation,
            snapshot,
        )

        cart = get_checkout_cart(
            db,
            snapshot,
        )

        # Recheck expiry after snapshot validation.
        validate_confirmation_state(
            confirmation,
            require_approved=True,
        )

        # Create order header.
        order = create_order_record(
            db,
            snapshot,
            confirmation,
        )

        # Create historical order item snapshots.
        items = build_order_items(
            order,
            snapshot,
        )

        validate_order_totals(
            order,
            items,
        )

        db.add_all(items)

        # Ensure inserts succeed before consuming
        # the confirmation.
        db.flush()

        consume_confirmation(
            confirmation
        )

        # Flush consumed state before bulk revocation.
        db.flush()

        # Revoke any remaining usable confirmations
        # associated with this cart.
        revoke_cart_confirmations(
            db,
            cart,
        )

        mark_cart_ordered(cart)

        db.flush()

        # Load the persisted order items before
        # constructing the response.
        db.refresh(
            order,
            attribute_names=["items"],
        )

        response = OrderResponse.model_validate(
            order
        )

        # Commit only when this operation owns the transaction.
        if commit:
            db.commit()

        return response

    except Exception:
        db.rollback()
        raise
