
from decimal import Decimal

from sqlalchemy import CheckConstraint, Numeric
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import configure_mappers

from backend.app.db.base import Base
from backend.app.models import (
    Cart,
    CartItem,
    Order,
    OrderConfirmation,
    OrderItem,
)


def constraint_names(model):
    return {
        constraint.name
        for constraint in model.__table__.constraints
    }


def test_commerce_tables_registered():
    expected = {
        "carts",
        "cart_items",
        "order_confirmations",
        "orders",
        "order_items",
    }

    assert expected.issubset(Base.metadata.tables)


def test_cart_version_constraint():
    assert "ck_carts_version" in constraint_names(Cart)


def test_single_active_cart_index():
    index = next(
        index
        for index in Cart.__table__.indexes
        if index.name == "uq_carts_user_active"
    )

    assert index.unique is True
    assert list(index.columns.keys()) == ["user_id"]
    assert str(
        index.dialect_options["postgresql"]["where"]
    ) == "status = 'active'"


def test_cart_item_unique_dish():
    assert (
        "uq_cart_items_cart_dish"
        in constraint_names(CartItem)
    )


def test_cart_item_quantity_constraint():
    assert (
        "ck_cart_items_quantity"
        in constraint_names(CartItem)
    )


def test_cart_item_relationship():
    configure_mappers()

    cart = Cart(version=1, status="active")
    item = CartItem(dish_id="D0001", quantity=2)

    cart.items.append(item)

    assert item.cart is cart
    assert item in cart.items


def test_confirmation_required_fields():
    columns = OrderConfirmation.__table__.c

    required = {
        "user_id",
        "cart_id",
        "address_id",
        "cart_version",
        "total_amount",
        "snapshot_hash",
        "expires_at",
    }

    for field in required:
        assert columns[field].nullable is False


def test_confirmation_high_value_constraint():
    constraints = {
        constraint.name: str(constraint.sqltext)
        for constraint in
        OrderConfirmation.__table__.constraints
        if isinstance(constraint, CheckConstraint)
    }

    assert (
        constraints["ck_confirmations_high_value"]
        == "total_amount <= 2000 OR required_approvals = 2"
    )


def test_confirmation_approval_constraints():
    names = constraint_names(OrderConfirmation)

    assert "ck_confirmations_required_approvals" in names
    assert "ck_confirmations_approval_count" in names
    assert "ck_confirmations_approved_state" in names


def test_confirmation_consumed_constraint():
    assert (
        "ck_confirmations_consumed_state"
        in constraint_names(OrderConfirmation)
    )


def test_confirmation_expiry_constraint():
    assert (
        "ck_confirmations_expiry"
        in constraint_names(OrderConfirmation)
    )


def test_order_unique_confirmation():
    assert (
        Order.__table__.c.confirmation_id.unique
        is True
    )


def test_order_unique_cart():
    assert Order.__table__.c.cart_id.unique is True


def test_order_money_types():
    for field in (
        "subtotal",
        "delivery_fee",
        "total_amount",
    ):
        column_type = Order.__table__.c[field].type

        assert isinstance(column_type, Numeric)
        assert column_type.scale == 2


def test_order_total_constraint():
    assert "ck_orders_total" in constraint_names(Order)


def test_order_address_snapshot_type():
    assert isinstance(
        Order.__table__.c.delivery_address.type,
        JSONB,
    )


def test_order_item_snapshot_type():
    assert isinstance(
        OrderItem.__table__.c.dish_snapshot.type,
        JSONB,
    )


def test_order_item_line_total_constraint():
    assert (
        "ck_order_items_line_total"
        in constraint_names(OrderItem)
    )


def test_order_item_purchase_mapping():
    item = OrderItem(
        dish_id="D0001",
        restaurant_id="R001",
        dish_name="Mysore Masala Dosa",
        restaurant_name="Chaat Hub 1",
        quantity=2,
        unit_price=Decimal("343.00"),
        line_total=Decimal("686.00"),
        dish_snapshot={
            "veg_type": "veg",
            "allergens": [],
        },
    )

    assert item.quantity == 2
    assert item.unit_price == Decimal("343.00")
    assert item.line_total == Decimal("686.00")


def test_order_item_relationship():
    order = Order(
        status="placed",
        subtotal=Decimal("686.00"),
        delivery_fee=Decimal("0.00"),
        total_amount=Decimal("686.00"),
    )

    item = OrderItem(
        dish_id="D0001",
        quantity=2,
    )

    order.items.append(item)

    assert item.order is order
    assert item in order.items
