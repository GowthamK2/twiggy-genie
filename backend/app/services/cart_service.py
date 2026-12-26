
from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from backend.app.models import (
    Cart,
    CartItem,
    Dish,
    OrderConfirmation,
    Restaurant,
    User,
)
from backend.app.schemas.cart import (
    AddCartItemRequest,
    CartItemResponse,
    CartResponse,
    CartRestrictions,
    CartViolationResponse,
    UpdateCartItemRequest,
)
from backend.app.services.catalogue_service import (
    get_dish,
    get_restaurant,
)
from backend.app.services.safety_service import (
    CartLine,
    SafetyError,
    SafetyPolicy,
    build_safety_policy,
    merge_safety_policies,
    validate_cart,
)

DELIVERY_FEE = Decimal("0.00")


class CartNotFoundError(ValueError):
    """Requested cart resource was not found."""


class CartContextError(ValueError):
    """Cart operation cannot be completed."""


def lock_user(
    db: Session,
    user: User,
) -> User:
    statement = (
        select(User)
        .where(User.id == user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    locked_user = db.scalars(
        statement
    ).one_or_none()

    if locked_user is None or not locked_user.is_active:
        raise CartContextError(
            "User is unavailable"
        )

    return locked_user


def get_active_cart(
    db: Session,
    user: User,
    *,
    lock: bool = False,
    create: bool = False,
) -> Cart | None:
    statement = (
        select(Cart)
        .where(
            Cart.user_id == user.id,
            Cart.status == "active",
        )
        .execution_options(populate_existing=True)
    )

    if lock:
        statement = statement.with_for_update()

    cart = db.scalars(
        statement
    ).one_or_none()

    if cart is None and create:
        cart = Cart(
            user_id=user.id,
            status="active",
            version=1,
        )

        db.add(cart)
        db.flush()

    return cart


def load_cart_items(
    db: Session,
    cart: Cart,
) -> list[CartItem]:
    statement = (
        select(CartItem)
        .where(CartItem.cart_id == cart.id)
        .order_by(
            CartItem.created_at.asc(),
            CartItem.id.asc(),
        )
    )

    return list(
        db.scalars(statement).all()
    )


def find_cart_item(
    db: Session,
    cart: Cart,
    dish_id: str,
) -> CartItem | None:
    statement = select(CartItem).where(
        CartItem.cart_id == cart.id,
        CartItem.dish_id == dish_id,
    )

    return db.scalars(
        statement
    ).one_or_none()


def load_cart_lines(
    db: Session,
    cart: Cart | None,
) -> list[CartLine]:
    if cart is None:
        return []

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
        .where(CartItem.cart_id == cart.id)
        .order_by(
            CartItem.created_at.asc(),
            CartItem.id.asc(),
        )
        .execution_options(populate_existing=True)
    )

    rows = db.execute(statement).all()

    return [
        CartLine(
            dish=dish,
            restaurant=restaurant,
            quantity=item.quantity,
        )
        for item, dish, restaurant in rows
    ]


def load_persisted_policy(
    cart: Cart,
) -> SafetyPolicy:
    return SafetyPolicy(
        allowed_types=frozenset(
            cart.allowed_veg_types
        ),
        requires_jain=cart.requires_jain,
        excluded_allergens=frozenset(
            cart.excluded_allergens
        ),
        max_total=cart.max_total,
    )


def resolve_cart_policy(
    user: User,
    restrictions: CartRestrictions | None = None,
    *,
    cart: Cart | None = None,
) -> SafetyPolicy:
    restrictions = (
        restrictions or CartRestrictions()
    )

    current_policy = build_safety_policy(
        user=user,
        requested_diet=restrictions.diet,
        additional_allergens=(
            restrictions.exclude_allergens
        ),
        requested_budget=restrictions.max_total,
    )

    if cart is None:
        return current_policy

    return merge_safety_policies(
        load_persisted_policy(cart),
        current_policy,
    )


def persist_cart_policy(
    cart: Cart,
    policy: SafetyPolicy,
) -> None:
    cart.allowed_veg_types = sorted(
        policy.allowed_types
    )

    cart.excluded_allergens = sorted(
        policy.excluded_allergens
    )

    cart.max_total = policy.max_total
    cart.requires_jain = policy.requires_jain


def calculate_delivery_fee(
    lines: list[CartLine],
) -> Decimal:
    if not lines:
        return Decimal("0.00")

    return DELIVERY_FEE


def validate_cart_context(
    lines: list[CartLine],
) -> None:
    cities = {
        line.restaurant.city
        for line in lines
    }

    if len(cities) > 1:
        raise CartContextError(
            "Cart cannot contain dishes "
            "from different cities"
        )


def validate_proposed_cart(
    user: User,
    lines: list[CartLine],
    restrictions: CartRestrictions | None = None,
    *,
    cart: Cart | None = None,
) -> SafetyPolicy:
    validate_cart_context(lines)

    policy = resolve_cart_policy(
        user,
        restrictions,
        cart=cart,
    )

    result = validate_cart(
        lines=lines,
        policy=policy,
        delivery_fee=calculate_delivery_fee(
            lines
        ),
    )

    if not result.allowed:
        raise SafetyError(result)

    return policy


def revoke_cart_confirmations(
    db: Session,
    cart: Cart,
) -> None:
    statement = (
        update(OrderConfirmation)
        .where(
            OrderConfirmation.cart_id == cart.id,
            OrderConfirmation.user_id == cart.user_id,
            OrderConfirmation.status.in_(
                ["pending", "approved"]
            ),
        )
        .values(status="revoked")
    )

    db.execute(statement)


def mark_cart_changed(
    db: Session,
    cart: Cart,
) -> None:
    cart.version += 1

    revoke_cart_confirmations(
        db,
        cart,
    )


def build_cart_response(
    db: Session,
    user: User,
    cart: Cart | None,
    restrictions: CartRestrictions | None = None,
) -> CartResponse:
    lines = load_cart_lines(
        db,
        cart,
    )

    policy = resolve_cart_policy(
        user,
        restrictions,
        cart=cart,
    )

    result = validate_cart(
        lines=lines,
        policy=policy,
        delivery_fee=calculate_delivery_fee(
            lines
        ),
    )

    items = [
        CartItemResponse(
            dish_id=line.dish.id,
            dish_name=line.dish.name,
            restaurant_id=line.restaurant.id,
            restaurant_name=line.restaurant.name,
            city=line.restaurant.city,
            veg_type=line.dish.veg_type,
            jain_friendly=line.dish.jain_friendly,
            allergens=line.dish.allergens,
            quantity=line.quantity,
            unit_price=line.dish.price,
            line_total=(
                line.dish.price * line.quantity
            ),
            restaurant_open=line.restaurant.is_open,
        )
        for line in lines
    ]

    violations = [
        CartViolationResponse(
            code=violation.code,
            message=violation.message,
            dish_id=violation.dish_id,
        )
        for violation in result.violations
    ]

    if len({item.city for item in items}) > 1:
        violations.append(
            CartViolationResponse(
                code="CITY_MISMATCH",
                message=(
                    "Cart contains dishes "
                    "from different cities"
                ),
            )
        )

    return CartResponse(
        cart_id=cart.id if cart else None,
        version=cart.version if cart else 0,
        items=items,
        item_count=sum(
            item.quantity
            for item in items
        ),
        subtotal=result.subtotal,
        delivery_fee=result.delivery_fee,
        total=result.total,
        effective_max_total=policy.max_total,
        effective_allergens=sorted(
            policy.excluded_allergens
        ),
        allowed_veg_types=sorted(
            policy.allowed_types
        ),
        requires_jain=policy.requires_jain,
        checkout_allowed=not violations,
        required_approvals=(
            result.required_approvals
            if not violations else 0
        ),
        violations=violations,
    )


def view_cart(
    db: Session,
    user: User,
) -> CartResponse:
    cart = get_active_cart(
        db,
        user,
    )

    return build_cart_response(
        db,
        user,
        cart,
    )


def add_cart_item(
    db: Session,
    user: User,
    request: AddCartItemRequest,
    *,
    commit: bool = True,
) -> CartResponse:
    """Add an item, optionally deferring commit to the caller."""

    try:
        user = lock_user(db, user)

        dish = get_dish(
            db,
            request.dish_id,
        )

        restaurant = get_restaurant(
            db,
            dish.restaurant_id,
        )

        cart = get_active_cart(
            db,
            user,
            lock=True,
            create=True,
        )

        if cart is None:
            raise CartContextError(
                "Unable to create cart"
            )

        existing = find_cart_item(
            db,
            cart,
            dish.id,
        )

        lines = load_cart_lines(
            db,
            cart,
        )

        proposed_quantity = request.quantity

        if existing is not None:
            proposed_quantity += existing.quantity

        proposed_lines = [
            line
            for line in lines
            if line.dish.id != dish.id
        ]

        proposed_lines.append(
            CartLine(
                dish=dish,
                restaurant=restaurant,
                quantity=proposed_quantity,
            )
        )

        policy = validate_proposed_cart(
            user,
            proposed_lines,
            request,
            cart=cart,
        )

        if existing is None:
            db.add(
                CartItem(
                    cart_id=cart.id,
                    dish_id=dish.id,
                    quantity=proposed_quantity,
                )
            )
        else:
            existing.quantity = proposed_quantity

        persist_cart_policy(
            cart,
            policy,
        )

        mark_cart_changed(
            db,
            cart,
        )

        db.flush()

        response = build_cart_response(
            db,
            user,
            cart,
        )

        if commit:
            db.commit()

        return response

    except Exception:
        db.rollback()
        raise


def update_cart_item(
    db: Session,
    user: User,
    dish_id: str,
    request: UpdateCartItemRequest,
    *,
    commit: bool = True,
) -> CartResponse:
    try:
        user = lock_user(db, user)

        cart = get_active_cart(
            db,
            user,
            lock=True,
        )

        if cart is None:
            raise CartNotFoundError(
                "Active cart not found"
            )

        item = find_cart_item(
            db,
            cart,
            dish_id,
        )

        if item is None:
            raise CartNotFoundError(
                "Dish not found in cart"
            )

        lines = load_cart_lines(
            db,
            cart,
        )

        proposed_lines = [
            CartLine(
                dish=line.dish,
                restaurant=line.restaurant,
                quantity=(
                    request.quantity
                    if line.dish.id == dish_id
                    else line.quantity
                ),
            )
            for line in lines
        ]

        policy = resolve_cart_policy(
            user,
            request,
            cart=cart,
        )

        if request.quantity >= item.quantity:
            policy = validate_proposed_cart(
                user,
                proposed_lines,
                request,
                cart=cart,
            )

        item.quantity = request.quantity

        persist_cart_policy(
            cart,
            policy,
        )

        mark_cart_changed(
            db,
            cart,
        )

        db.flush()

        response = build_cart_response(
            db,
            user,
            cart,
        )

        if commit:
            db.commit()

        return response

    except Exception:
        db.rollback()
        raise


def remove_cart_item(
    db: Session,
    user: User,
    dish_id: str,
    *,
    commit: bool = True,
) -> CartResponse:
    try:
        user = lock_user(db, user)

        cart = get_active_cart(
            db,
            user,
            lock=True,
        )

        if cart is None:
            raise CartNotFoundError(
                "Active cart not found"
            )

        item = find_cart_item(
            db,
            cart,
            dish_id,
        )

        if item is None:
            raise CartNotFoundError(
                "Dish not found in cart"
            )

        policy = resolve_cart_policy(
            user,
            cart=cart,
        )

        db.delete(item)

        persist_cart_policy(
            cart,
            policy,
        )

        mark_cart_changed(
            db,
            cart,
        )

        db.flush()

        response = build_cart_response(
            db,
            user,
            cart,
        )

        if commit:
            db.commit()

        return response

    except Exception:
        db.rollback()
        raise


def clear_cart(
    db: Session,
    user: User,
) -> CartResponse:
    try:
        user = lock_user(db, user)

        cart = get_active_cart(
            db,
            user,
            lock=True,
        )

        if cart is not None:
            items = load_cart_items(
                db,
                cart,
            )

            for item in items:
                db.delete(item)

            cart.status = "abandoned"

            mark_cart_changed(
                db,
                cart,
            )

            db.flush()

        response = build_cart_response(
            db,
            user,
            None,
        )

        db.commit()

        return response

    except Exception:
        db.rollback()
        raise
