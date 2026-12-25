
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest

from backend.app.services.checkout_service import (
    ConfirmationExpiredError,
    ConfirmationStateError,
)
from backend.app.services.order_service import (
    OrderConflictError,
    build_order_items,
    consume_confirmation,
    mark_cart_ordered,
    validate_order_totals,
)


@pytest.fixture
def order():
    return SimpleNamespace(
        id=uuid4(),
        subtotal=Decimal("500.00"),
        delivery_fee=Decimal("0.00"),
        total_amount=Decimal("500.00"),
    )


@pytest.fixture
def snapshot():
    return SimpleNamespace(
        payload={
            "items": [
                {
                    "dish_id": "D0001",
                    "restaurant_id": "R001",
                    "dish_name": "Synthetic Test Dish",
                    "restaurant_name": "Test Restaurant",
                    "quantity": 2,
                    "unit_price": "250.00",
                    "line_total": "500.00",
                    "veg_type": "veg",
                    "allergens": [],
                }
            ]
        }
    )


@pytest.fixture
def items(order, snapshot):
    return build_order_items(
        order,
        snapshot,
    )


@pytest.fixture
def confirmation():
    return SimpleNamespace(
        id=uuid4(),
        status="approved",
        required_approvals=1,
        approval_count=1,
        approved_at=datetime.now(UTC),
        consumed_at=None,
        expires_at=datetime.now(UTC)
        + timedelta(minutes=10),
    )


@pytest.fixture
def cart():
    return SimpleNamespace(
        id=uuid4(),
        status="active",
        version=3,
    )


def test_build_order_items(
    order,
    snapshot,
):
    items = build_order_items(
        order,
        snapshot,
    )

    assert len(items) == 1

    item = items[0]

    assert item.order_id == order.id
    assert item.dish_id == "D0001"
    assert item.restaurant_id == "R001"
    assert item.quantity == 2
    assert item.unit_price == Decimal("250.00")
    assert item.line_total == Decimal("500.00")


def test_item_snapshot_is_independent(
    order,
    snapshot,
):
    items = build_order_items(
        order,
        snapshot,
    )

    snapshot.payload["items"][0][
        "dish_name"
    ] = "Changed Name"

    snapshot.payload["items"][0][
        "allergens"
    ].append("peanut")

    assert (
        items[0].dish_snapshot["dish_name"]
        == "Synthetic Test Dish"
    )

    assert (
        items[0].dish_snapshot["allergens"]
        == []
    )


def test_empty_snapshot_rejected(
    order,
    snapshot,
):
    snapshot.payload["items"] = []

    with pytest.raises(
        OrderConflictError,
        match="empty order",
    ):
        build_order_items(
            order,
            snapshot,
        )


def test_valid_order_totals(
    order,
    items,
):
    validate_order_totals(
        order,
        items,
    )


def test_valid_delivery_fee(
    order,
    items,
):
    order.delivery_fee = Decimal("40.00")
    order.total_amount = Decimal("540.00")

    validate_order_totals(
        order,
        items,
    )


def test_empty_order_items_rejected(
    order,
):
    with pytest.raises(
        OrderConflictError
    ):
        validate_order_totals(
            order,
            [],
        )


def test_line_total_mismatch(
    order,
    items,
):
    items[0].line_total = Decimal("450.00")

    with pytest.raises(
        OrderConflictError,
        match="item total mismatch",
    ):
        validate_order_totals(
            order,
            items,
        )


def test_subtotal_mismatch(
    order,
    items,
):
    order.subtotal = Decimal("600.00")

    with pytest.raises(
        OrderConflictError,
        match="subtotal mismatch",
    ):
        validate_order_totals(
            order,
            items,
        )


def test_total_mismatch(
    order,
    items,
):
    order.total_amount = Decimal("600.00")

    with pytest.raises(
        OrderConflictError,
        match="Order total mismatch",
    ):
        validate_order_totals(
            order,
            items,
        )


def test_duplicate_dish_rejected(
    order,
    items,
):
    with pytest.raises(
        OrderConflictError,
        match="Duplicate order item",
    ):
        validate_order_totals(
            order,
            [items[0], items[0]],
        )


@pytest.mark.parametrize(
    "quantity",
    [0, -1, 100],
)
def test_invalid_quantity_rejected(
    order,
    items,
    quantity,
):
    items[0].quantity = quantity

    with pytest.raises(
        OrderConflictError,
        match="quantity",
    ):
        validate_order_totals(
            order,
            items,
        )


@pytest.mark.parametrize(
    "amount",
    [
        Decimal(-1),
        Decimal("NaN"),
        Decimal("Infinity"),
    ],
)
def test_invalid_unit_price_rejected(
    order,
    items,
    amount,
):
    items[0].unit_price = amount

    with pytest.raises(
        OrderConflictError,
        match="item amount",
    ):
        validate_order_totals(
            order,
            items,
        )


@pytest.mark.parametrize(
    "amount",
    [
        Decimal(-1),
        Decimal("NaN"),
        Decimal("Infinity"),
    ],
)
def test_invalid_delivery_fee_rejected(
    order,
    items,
    amount,
):
    order.delivery_fee = amount

    with pytest.raises(
        OrderConflictError,
        match="Invalid order amount",
    ):
        validate_order_totals(
            order,
            items,
        )


def test_consume_approved_confirmation(
    confirmation,
):
    consume_confirmation(
        confirmation
    )

    assert confirmation.status == "consumed"
    assert confirmation.consumed_at is not None


def test_confirmation_replay_rejected(
    confirmation,
):
    consume_confirmation(
        confirmation
    )

    with pytest.raises(
        ConfirmationStateError
    ):
        consume_confirmation(
            confirmation
        )


def test_pending_confirmation_rejected(
    confirmation,
):
    confirmation.status = "pending"
    confirmation.approval_count = 0
    confirmation.approved_at = None

    with pytest.raises(
        ConfirmationStateError
    ):
        consume_confirmation(
            confirmation
        )


def test_expired_confirmation_rejected(
    confirmation,
):
    confirmation.expires_at = (
        datetime.now(UTC)
        - timedelta(seconds=1)
    )

    with pytest.raises(
        ConfirmationExpiredError
    ):
        consume_confirmation(
            confirmation
        )


def test_revoked_confirmation_rejected(
    confirmation,
):
    confirmation.status = "revoked"

    with pytest.raises(
        ConfirmationStateError
    ):
        consume_confirmation(
            confirmation
        )


def test_partial_high_value_approval_rejected(
    confirmation,
):
    confirmation.required_approvals = 2
    confirmation.approval_count = 1
    confirmation.status = "pending"
    confirmation.approved_at = None

    with pytest.raises(
        ConfirmationStateError
    ):
        consume_confirmation(
            confirmation
        )


def test_complete_high_value_approval(
    confirmation,
):
    confirmation.required_approvals = 2
    confirmation.approval_count = 2

    consume_confirmation(
        confirmation
    )

    assert confirmation.status == "consumed"


def test_mark_cart_ordered(cart):
    mark_cart_ordered(cart)

    assert cart.status == "ordered"
    assert cart.version == 4


@pytest.mark.parametrize(
    "status",
    ["ordered", "abandoned"],
)
def test_inactive_cart_rejected(
    cart,
    status,
):
    cart.status = status

    with pytest.raises(
        OrderConflictError
    ):
        mark_cart_ordered(cart)
