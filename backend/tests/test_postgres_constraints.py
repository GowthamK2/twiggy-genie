
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError

from backend.app.core.config import get_settings
from backend.app.db.base import Base
from backend.app.db.session import engine


@pytest.fixture
def db():
    """Run each test in an isolated rollback-only transaction."""

    settings = get_settings()

    if (
        settings.app_env not in {"development", "testing"}
        or settings.postgres_host not in {"127.0.0.1", "localhost"}
        or settings.postgres_db != "twiggy_genie"
        or settings.postgres_port != 5433
    ):
        pytest.fail("Integration tests require local development PostgreSQL")

    with engine.connect() as connection:
        transaction = connection.begin()

        try:
            yield connection
        finally:
            transaction.rollback()


@pytest.fixture
def tables():
    """Return registered SQLAlchemy table definitions."""

    import backend.app.models  # noqa: F401

    return Base.metadata.tables


@pytest.fixture
def sample(db, tables):
    """Insert temporary synthetic commerce records."""

    user_id = uuid4()
    address_id = uuid4()
    cart_id = uuid4()
    item_id = uuid4()
    confirmation_id = uuid4()

    now = datetime.now(UTC)

    db.execute(
        insert(tables["users"]).values(
            id=user_id,
            email=f"test-{user_id.hex}@example.com",
            full_name="Integration Test User",
            password_hash="test-only-placeholder",
            diet="veg",
            allergens=["peanut"],
            default_budget=Decimal("500.00"),
            is_active=True,
        )
    )

    db.execute(
        insert(tables["addresses"]).values(
            id=address_id,
            user_id=user_id,
            label="Test Home",
            address_line="Synthetic test address",
            city="Chennai",
            lat=13.0827,
            lng=80.2707,
            is_default=True,
        )
    )

    db.execute(
        insert(tables["restaurants"]).values(
            id="T001",
            name="Test Restaurant",
            city="Chennai",
            cuisine="South Indian",
            description="Synthetic integration test record",
            lat=13.0827,
            lng=80.2707,
            rating=4.5,
            open_hours="09:00-22:00",
            is_open=True,
            price_band=2,
        )
    )

    db.execute(
        insert(tables["dishes"]).values(
            id="T0001",
            restaurant_id="T001",
            name="Test Idli",
            veg_type="veg",
            jain_friendly=True,
            spice_level=0,
            allergens=[],
            price=Decimal("100.00"),
            prep_minutes=10,
            rating=4.5,
        )
    )

    db.execute(
        insert(tables["carts"]).values(
            id=cart_id,
            user_id=user_id,
            status="active",
            version=1,
        )
    )

    db.execute(
        insert(tables["cart_items"]).values(
            id=item_id,
            cart_id=cart_id,
            dish_id="T0001",
            quantity=2,
        )
    )

    db.execute(
        insert(tables["order_confirmations"]).values(
            id=confirmation_id,
            user_id=user_id,
            cart_id=cart_id,
            address_id=address_id,
            cart_version=1,
            total_amount=Decimal("230.00"),
            snapshot_hash="a" * 64,
            status="pending",
            required_approvals=1,
            approval_count=0,
            created_at=now,
            expires_at=now + timedelta(minutes=5),
        )
    )

    return {
        "users": user_id,
        "addresses": address_id,
        "restaurants": "T001",
        "dishes": "T0001",
        "carts": cart_id,
        "cart_items": item_id,
        "order_confirmations": confirmation_id,
    }


def assert_rejected(db, statement, constraint_name, sqlstate="23514"):
    """Verify the exact PostgreSQL integrity violation."""

    with pytest.raises(IntegrityError) as exc_info, db.begin_nested():
        db.execute(statement)

    original = exc_info.value.orig

    assert original.sqlstate == sqlstate
    assert original.diag.constraint_name == constraint_name


def test_valid_records_inserted(db, tables, sample):
    for table_name, record_id in sample.items():
        table = tables[table_name]

        result = db.execute(
            select(table.c.id).where(table.c.id == record_id)
        ).scalar_one()

        assert result == record_id


@pytest.mark.parametrize(
    ("table_name", "changes", "constraint"),
    [
        (
            "restaurants",
            {"rating": 6},
            "ck_restaurants_rating",
        ),
        (
            "restaurants",
            {"price_band": 5},
            "ck_restaurants_price_band",
        ),
        (
            "restaurants",
            {"lat": 100},
            "ck_restaurants_latitude",
        ),
        (
            "users",
            {"diet": "invalid"},
            "ck_users_diet",
        ),
        (
            "users",
            {"default_budget": Decimal("-100.00")},
            "ck_users_default_budget",
        ),
        (
            "users",
            {"email": "UPPERCASE@example.com"},
            "ck_users_email_normalized",
        ),
        (
            "addresses",
            {"lng": 200},
            "ck_addresses_longitude",
        ),
        (
            "dishes",
            {"spice_level": 6},
            "ck_dishes_spice_level",
        ),
        (
            "dishes",
            {"spice_level": -1},
            "ck_dishes_spice_level",
        ),
        (
            "dishes",
            {"price": Decimal("-10.00")},
            "ck_dishes_price",
        ),
        (
            "dishes",
            {"veg_type": "unknown"},
            "ck_dishes_veg_type",
        ),
        (
            "dishes",
            {"prep_minutes": -5},
            "ck_dishes_prep_minutes",
        ),
        (
            "carts",
            {"version": 0},
            "ck_carts_version",
        ),
        (
            "carts",
            {"status": "invalid"},
            "ck_carts_status",
        ),
        (
            "cart_items",
            {"quantity": 0},
            "ck_cart_items_quantity",
        ),
        (
            "cart_items",
            {"quantity": 100},
            "ck_cart_items_quantity",
        ),
        (
            "order_confirmations",
            {"total_amount": Decimal("2000.01")},
            "ck_confirmations_high_value",
        ),
        (
            "order_confirmations",
            {"approval_count": 2},
            "ck_confirmations_approval_count",
        ),
        (
            "order_confirmations",
            {"status": "approved"},
            "ck_confirmations_approved_state",
        ),
        (
            "order_confirmations",
            {"consumed_at": datetime.now(UTC)},
            "ck_confirmations_consumed_state",
        ),
        (
            "order_confirmations",
            {"expires_at": datetime(2000, 1, 1, tzinfo=UTC)},
            "ck_confirmations_expiry",
        ),
    ],
)
def test_check_constraints(
    db,
    tables,
    sample,
    table_name,
    changes,
    constraint,
):
    table = tables[table_name]

    statement = (
        update(table)
        .where(table.c.id == sample[table_name])
        .values(**changes)
    )

    assert_rejected(db, statement, constraint)


def test_zero_spice_level_allowed(db, tables, sample):
    dishes = tables["dishes"]

    spice = db.execute(
        select(dishes.c.spice_level).where(
            dishes.c.id == sample["dishes"]
        )
    ).scalar_one()

    assert spice == 0


def test_duplicate_active_cart_rejected(db, tables, sample):
    statement = insert(tables["carts"]).values(
        id=uuid4(),
        user_id=sample["users"],
        status="active",
        version=1,
    )

    assert_rejected(
        db,
        statement,
        "uq_carts_user_active",
        sqlstate="23505",
    )


def test_multiple_historical_carts_allowed(db, tables, sample):
    for status in ("ordered", "abandoned"):
        db.execute(
            insert(tables["carts"]).values(
                id=uuid4(),
                user_id=sample["users"],
                status=status,
                version=1,
            )
        )


def test_duplicate_default_address_rejected(db, tables, sample):
    statement = insert(tables["addresses"]).values(
        id=uuid4(),
        user_id=sample["users"],
        label="Another Home",
        address_line="Synthetic second address",
        city="Chennai",
        lat=13.08,
        lng=80.27,
        is_default=True,
    )

    assert_rejected(
        db,
        statement,
        "uq_addresses_user_default",
        sqlstate="23505",
    )


def test_duplicate_cart_dish_rejected(db, tables, sample):
    statement = insert(tables["cart_items"]).values(
        id=uuid4(),
        cart_id=sample["carts"],
        dish_id=sample["dishes"],
        quantity=1,
    )

    assert_rejected(
        db,
        statement,
        "uq_cart_items_cart_dish",
        sqlstate="23505",
    )


def test_orphan_dish_rejected(db, tables, sample):
    statement = (
        update(tables["dishes"])
        .where(tables["dishes"].c.id == sample["dishes"])
        .values(restaurant_id="Z999")
    )

    assert_rejected(
        db,
        statement,
        "dishes_restaurant_id_fkey",
        sqlstate="23503",
    )


def test_exact_high_value_boundary_allowed(db, tables, sample):
    confirmations = tables["order_confirmations"]

    db.execute(
        update(confirmations)
        .where(confirmations.c.id == sample["order_confirmations"])
        .values(
            total_amount=Decimal("2000.00"),
            required_approvals=1,
        )
    )


def test_high_value_with_two_approvals_allowed(db, tables, sample):
    confirmations = tables["order_confirmations"]

    db.execute(
        update(confirmations)
        .where(confirmations.c.id == sample["order_confirmations"])
        .values(
            total_amount=Decimal("2500.00"),
            required_approvals=2,
        )
    )


@pytest.fixture
def purchased_order(db, tables, sample):
    """Create an illustrative completed purchase fixture."""

    now = datetime.now(UTC)
    order_id = uuid4()
    order_item_id = uuid4()

    confirmations = tables["order_confirmations"]

    db.execute(
        update(confirmations)
        .where(confirmations.c.id == sample["order_confirmations"])
        .values(
            status="consumed",
            approval_count=1,
            approved_at=now,
            consumed_at=now,
        )
    )

    carts = tables["carts"]

    db.execute(
        update(carts)
        .where(carts.c.id == sample["carts"])
        .values(status="ordered")
    )

    order_values = {
        "id": order_id,
        "user_id": sample["users"],
        "cart_id": sample["carts"],
        "confirmation_id": sample["order_confirmations"],
        "status": "placed",
        "subtotal": Decimal("200.00"),
        "delivery_fee": Decimal("30.00"),
        "total_amount": Decimal("230.00"),
        "delivery_address": {
            "city": "Chennai",
            "address_line": "Synthetic test address",
        },
        "eta_minutes": 25,
    }

    db.execute(insert(tables["orders"]).values(**order_values))

    db.execute(
        insert(tables["order_items"]).values(
            id=order_item_id,
            order_id=order_id,
            dish_id=sample["dishes"],
            restaurant_id=sample["restaurants"],
            dish_name="Test Idli",
            restaurant_name="Test Restaurant",
            quantity=2,
            unit_price=Decimal("100.00"),
            line_total=Decimal("200.00"),
            dish_snapshot={"veg_type": "veg", "allergens": []},
        )
    )

    return {
        "order_id": order_id,
        "order_item_id": order_item_id,
        "values": order_values,
    }


def test_order_total_mismatch_rejected(db, tables, purchased_order):
    orders = tables["orders"]

    statement = (
        update(orders)
        .where(orders.c.id == purchased_order["order_id"])
        .values(total_amount=Decimal("1.00"))
    )

    assert_rejected(db, statement, "ck_orders_total")


def test_order_item_total_mismatch_rejected(
    db, tables, purchased_order
):
    items = tables["order_items"]

    statement = (
        update(items)
        .where(items.c.id == purchased_order["order_item_id"])
        .values(line_total=Decimal("1.00"))
    )

    assert_rejected(db, statement, "ck_order_items_line_total")


def test_duplicate_confirmation_rejected(
    db, tables, sample, purchased_order
):
    new_cart_id = uuid4()

    db.execute(
        insert(tables["carts"]).values(
            id=new_cart_id,
            user_id=sample["users"],
            status="active",
            version=1,
        )
    )

    values = purchased_order["values"].copy()
    values["id"] = uuid4()
    values["cart_id"] = new_cart_id

    assert_rejected(
        db,
        insert(tables["orders"]).values(**values),
        "orders_confirmation_id_key",
        sqlstate="23505",
    )


def test_duplicate_cart_order_rejected(
    db, tables, sample, purchased_order
):
    new_confirmation_id = uuid4()
    now = datetime.now(UTC)

    db.execute(
        insert(tables["order_confirmations"]).values(
            id=new_confirmation_id,
            user_id=sample["users"],
            cart_id=sample["carts"],
            address_id=sample["addresses"],
            cart_version=1,
            total_amount=Decimal("230.00"),
            snapshot_hash="b" * 64,
            status="consumed",
            required_approvals=1,
            approval_count=1,
            created_at=now,
            expires_at=now + timedelta(minutes=5),
            approved_at=now,
            consumed_at=now,
        )
    )

    values = purchased_order["values"].copy()
    values["id"] = uuid4()
    values["confirmation_id"] = new_confirmation_id

    assert_rejected(
        db,
        insert(tables["orders"]).values(**values),
        "orders_cart_id_key",
        sqlstate="23505",
    )
