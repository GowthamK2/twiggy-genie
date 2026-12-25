
import hashlib
import json
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import (
    Address,
    Cart,
    CartItem,
    Dish,
    Restaurant,
    User,
)
from backend.app.schemas.cart import CartResponse
from backend.app.schemas.checkout import (
    CheckoutAddressResponse,
)
from backend.app.services.cart_service import (
    build_cart_response,
    get_active_cart,
    lock_user,
    validate_proposed_cart,
)
from backend.app.services.eta_service import (
    estimate_delivery,
)
from backend.app.services.safety_service import (
    CartLine,
)


class CheckoutContextError(ValueError):
    """Checkout cannot proceed in the current state."""


class CheckoutNotFoundError(ValueError):
    """Requested checkout resource was not found."""


@dataclass(frozen=True)
class CheckoutSnapshot:
    user_id: UUID
    cart_id: UUID
    cart_version: int
    address_id: UUID

    cart: CartResponse
    delivery_address: CheckoutAddressResponse

    subtotal: Decimal
    delivery_fee: Decimal
    total_amount: Decimal

    eta_minutes: int
    required_approvals: int

    snapshot_hash: str
    payload: dict


def money_string(value: Decimal) -> str:
    if not value.is_finite():
        raise CheckoutContextError(
            "Invalid monetary amount"
        )

    if value < 0:
        raise CheckoutContextError(
            "Monetary amount cannot be negative"
        )

    return format(value, ".2f")


def canonical_json(payload: dict) -> str:
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def calculate_snapshot_hash(
    payload: dict,
) -> str:
    encoded = canonical_json(
        payload
    ).encode("utf-8")

    return hashlib.sha256(
        encoded
    ).hexdigest()


def resolve_checkout_address(
    db: Session,
    user: User,
    address_id: UUID | None = None,
) -> Address:
    statement = select(Address).where(
        Address.user_id == user.id
    )

    if address_id is not None:
        statement = statement.where(
            Address.id == address_id
        )
    else:
        statement = statement.where(
            Address.is_default.is_(True)
        )

    statement = (
        statement
        .with_for_update()
        .execution_options(
            populate_existing=True
        )
    )

    address = db.scalars(
        statement
    ).one_or_none()

    if address is None:
        if address_id is not None:
            raise CheckoutNotFoundError(
                "Delivery address not found"
            )

        raise CheckoutContextError(
            "A delivery address is required"
        )

    return address


def load_locked_checkout_lines(
    db: Session,
    cart: Cart,
) -> list[CartLine]:
    statement = (
        select(CartItem, Dish, Restaurant)
        .join(
            Dish,
            CartItem.dish_id == Dish.id,
        )
        .join(
            Restaurant,
            Dish.restaurant_id == Restaurant.id,
        )
        .where(
            CartItem.cart_id == cart.id
        )
        .order_by(Dish.id)
        .with_for_update(
            of=(CartItem, Dish, Restaurant)
        )
        .execution_options(
            populate_existing=True
        )
    )

    rows = db.execute(
        statement
    ).all()

    return [
        CartLine(
            dish=dish,
            restaurant=restaurant,
            quantity=item.quantity,
        )
        for item, dish, restaurant in rows
    ]


def validate_delivery_city(
    lines: list[CartLine],
    address: Address,
) -> None:
    if not lines:
        raise CheckoutContextError(
            "Cannot checkout an empty cart"
        )

    for line in lines:
        if line.restaurant.city != address.city:
            raise CheckoutContextError(
                "Delivery address city does not "
                "match the restaurant city"
            )


def calculate_checkout_eta(
    lines: list[CartLine],
    address: Address,
) -> int:
    if not lines:
        raise CheckoutContextError(
            "Cannot calculate ETA for an empty cart"
        )

    estimates = [
        estimate_delivery(
            restaurant_lat=line.restaurant.lat,
            restaurant_lng=line.restaurant.lng,
            customer_lat=address.lat,
            customer_lng=address.lng,
            prep_minutes=line.dish.prep_minutes,
        ).eta_minutes
        for line in lines
    ]

    return max(estimates)


def build_address_snapshot(
    address: Address,
) -> CheckoutAddressResponse:
    return CheckoutAddressResponse(
        id=address.id,
        label=address.label,
        address_line=address.address_line,
        city=address.city,
        postal_code=address.postal_code,
        lat=address.lat,
        lng=address.lng,
    )


def build_item_snapshots(
    lines: list[CartLine],
) -> list[dict]:
    items = []

    for line in sorted(
        lines,
        key=lambda item: item.dish.id,
    ):
        dish = line.dish
        restaurant = line.restaurant

        items.append(
            {
                "dish_id": dish.id,
                "dish_name": dish.name,
                "restaurant_id": restaurant.id,
                "restaurant_name": restaurant.name,
                "city": restaurant.city,
                "restaurant_open": restaurant.is_open,
                "restaurant_lat": restaurant.lat,
                "restaurant_lng": restaurant.lng,
                "veg_type": dish.veg_type,
                "jain_friendly": dish.jain_friendly,
                "allergens": sorted(dish.allergens),
                "spice_level": dish.spice_level,
                "prep_minutes": dish.prep_minutes,
                "quantity": line.quantity,
                "unit_price": money_string(
                    dish.price
                ),
                "line_total": money_string(
                    dish.price * line.quantity
                ),
            }
        )

    return items


def build_snapshot_payload(
    user: User,
    cart: Cart,
    cart_response: CartResponse,
    address: CheckoutAddressResponse,
    lines: list[CartLine],
    eta_minutes: int,
) -> dict:
    max_total = (
        cart_response.effective_max_total
    )

    return {
        "snapshot_version": 1,
        "user_id": str(user.id),
        "cart_id": str(cart.id),
        "cart_version": cart.version,
        "delivery_address": address.model_dump(
            mode="json"
        ),
        "items": build_item_snapshots(
            lines
        ),
        "policy": {
            "allowed_veg_types": sorted(
                cart_response.allowed_veg_types
            ),
            "excluded_allergens": sorted(
                cart_response.effective_allergens
            ),
            "requires_jain": (
                cart_response.requires_jain
            ),
            "max_total": (
                money_string(max_total)
                if max_total is not None
                else None
            ),
        },
        "amounts": {
            "subtotal": money_string(
                cart_response.subtotal
            ),
            "delivery_fee": money_string(
                cart_response.delivery_fee
            ),
            "total_amount": money_string(
                cart_response.total
            ),
        },
        "eta_minutes": eta_minutes,
        "required_approvals": (
            cart_response.required_approvals
        ),
    }


def build_checkout_snapshot(
    db: Session,
    user: User,
    address_id: UUID | None = None,
) -> CheckoutSnapshot:
    """Build a locked, authoritative checkout snapshot.

    The caller owns the transaction and must commit
    or roll back after completing the operation.
    """

    user = lock_user(
        db,
        user,
    )

    cart = get_active_cart(
        db,
        user,
        lock=True,
    )

    if cart is None:
        raise CheckoutNotFoundError(
            "Active cart not found"
        )

    address = resolve_checkout_address(
        db,
        user,
        address_id,
    )

    lines = load_locked_checkout_lines(
        db,
        cart,
    )

    validate_delivery_city(
        lines,
        address,
    )

    validate_proposed_cart(
        user,
        lines,
        cart=cart,
    )

    cart_response = build_cart_response(
        db,
        user,
        cart,
    )

    if not cart_response.checkout_allowed:
        raise CheckoutContextError(
            "Cart is not eligible for checkout"
        )

    # Numeric(10, 2) storage limit.
    if cart_response.total > Decimal(
        "99999999.99"
    ):
        raise CheckoutContextError(
            "Order total exceeds supported limit"
        )

    eta_minutes = calculate_checkout_eta(
        lines,
        address,
    )

    address_snapshot = build_address_snapshot(
        address
    )

    payload = build_snapshot_payload(
        user=user,
        cart=cart,
        cart_response=cart_response,
        address=address_snapshot,
        lines=lines,
        eta_minutes=eta_minutes,
    )

    snapshot_hash = calculate_snapshot_hash(
        payload
    )

    return CheckoutSnapshot(
        user_id=user.id,
        cart_id=cart.id,
        cart_version=cart.version,
        address_id=address.id,
        cart=cart_response,
        delivery_address=address_snapshot,
        subtotal=cart_response.subtotal,
        delivery_fee=cart_response.delivery_fee,
        total_amount=cart_response.total,
        eta_minutes=eta_minutes,
        required_approvals=(
            cart_response.required_approvals
        ),
        snapshot_hash=snapshot_hash,
        payload=payload,
    )
