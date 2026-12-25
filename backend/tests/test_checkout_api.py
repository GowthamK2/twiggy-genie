
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.session import engine, get_db
from backend.app.main import app
from backend.app.models import (
    Cart,
    Dish,
    Order,
    OrderConfirmation,
    OrderItem,
    Restaurant,
)
from backend.app.services import order_service

SIGNUP = "/api/v1/auth/signup"
ADDRESSES = "/api/v1/addresses"
PROFILE = "/api/v1/users/me"
CART = "/api/v1/cart"
ITEMS = f"{CART}/items"
PREVIEW = "/api/v1/checkout/preview"
CONFIRM = "/api/v1/checkout/confirm"
ORDERS = "/api/v1/orders"

TEST_PASSWORD = "TwiggyTest@123"


# --------------------------------------------------
# Database and API fixtures
# --------------------------------------------------


@pytest.fixture
def db():
    settings = get_settings()

    assert settings.app_env in (
        "development",
        "testing",
    )
    assert settings.postgres_host in (
        "localhost",
        "127.0.0.1",
    )
    assert settings.postgres_db == "twiggy_genie"
    assert settings.postgres_port == 5433

    with engine.connect() as connection:
        transaction = connection.begin()

        session = Session(
            bind=connection,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
        )

        try:
            yield session
        finally:
            session.close()

            if transaction.is_active:
                transaction.rollback()


@pytest.fixture
def client(db):
    def override_get_db():
        yield db

    app.dependency_overrides[get_db] = (
        override_get_db
    )

    try:
        with TestClient(
            app,
            raise_server_exceptions=False,
        ) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(
            get_db,
            None,
        )


def register_user(client, **overrides):
    payload = {
        "email": (
            f"checkout-{uuid4().hex}@example.com"
        ),
        "full_name": "Checkout Test User",
        "password": TEST_PASSWORD,
        "diet": "veg",
        "allergens": ["peanut"],
        "default_budget": None,
    }

    payload.update(overrides)

    response = client.post(
        SIGNUP,
        json=payload,
    )

    assert response.status_code == 201, response.text

    return {
        "Authorization": (
            f"Bearer {response.json()['access_token']}"
        )
    }


@pytest.fixture
def headers(client):
    return register_user(client)


def find_dish(db, *conditions):
    statement = (
        select(Dish)
        .join(
            Restaurant,
            Dish.restaurant_id == Restaurant.id,
        )
        .where(*conditions)
        .order_by(Dish.id)
        .limit(1)
    )

    dish = db.scalars(statement).first()

    assert dish is not None, (
        "Required checkout test dish not found"
    )

    return dish


@pytest.fixture
def safe_dish(db):
    return find_dish(
        db,
        Restaurant.is_open.is_(True),
        Restaurant.city == "Chennai",
        Dish.veg_type == "veg",
        Dish.price > 100,
        Dish.price <= 300,
        ~Dish.allergens.overlap(["peanut"]),
    )


# --------------------------------------------------
# Reusable workflow helpers
# --------------------------------------------------


def assert_status(response, expected):
    assert response.status_code == expected, (
        response.text
    )

    return response.json()


def create_address(client, headers, **overrides):
    payload = {
        "label": "Test Home",
        "address_line": "Synthetic checkout test address",
        "city": "Chennai",
        "postal_code": "600001",
        "lat": 13.0827,
        "lng": 80.2707,
        "is_default": True,
    }

    payload.update(overrides)

    return assert_status(
        client.post(
            ADDRESSES,
            headers=headers,
            json=payload,
        ),
        201,
    )


def add_item(
    client,
    headers,
    dish_id,
    quantity=1,
    **restrictions,
):
    return assert_status(
        client.post(
            ITEMS,
            headers=headers,
            json={
                "dish_id": dish_id,
                "quantity": quantity,
                **restrictions,
            },
        ),
        200,
    )


def prepare_checkout(
    client,
    headers,
    dish,
    quantity=1,
):
    create_address(client, headers)

    return add_item(
        client,
        headers,
        dish.id,
        quantity=quantity,
    )


def preview_checkout(
    client,
    headers,
    address_id=None,
):
    return assert_status(
        client.post(
            PREVIEW,
            headers=headers,
            json={
                "address_id": address_id,
            },
        ),
        200,
    )


def approve_checkout(
    client,
    headers,
    confirmation_id,
    step=1,
    password=TEST_PASSWORD,
):
    return client.post(
        CONFIRM,
        headers=headers,
        json={
            "confirmation_id": confirmation_id,
            "approved": True,
            "approval_step": step,
            "password": password,
        },
    )


def place_checkout(
    client,
    headers,
    confirmation_id,
):
    return client.post(
        ORDERS,
        headers=headers,
        json={
            "confirmation_id": confirmation_id,
        },
    )


def prepare_approved_checkout(
    client,
    headers,
    dish,
    quantity=1,
):
    prepare_checkout(
        client,
        headers,
        dish,
        quantity=quantity,
    )

    preview = preview_checkout(
        client,
        headers,
    )

    confirmation_id = preview[
        "confirmation_id"
    ]

    for step in range(
        1,
        preview["required_approvals"] + 1,
    ):
        approval = assert_status(
            approve_checkout(
                client,
                headers,
                confirmation_id,
                step=step,
            ),
            200,
        )

    assert approval["status"] == "approved"
    assert approval["ready_to_place"] is True

    return preview


def create_completed_checkout(
    client,
    headers,
    dish,
):
    preview = prepare_approved_checkout(
        client,
        headers,
        dish,
    )

    return assert_status(
        place_checkout(
            client,
            headers,
            preview["confirmation_id"],
        ),
        201,
    )


def get_confirmation(db, confirmation_id):
    return db.get(
        OrderConfirmation,
        UUID(confirmation_id),
        populate_existing=True,
    )


def count_orders(db, confirmation_id):
    return db.scalar(
        select(func.count())
        .select_from(Order)
        .where(
            Order.confirmation_id
            == UUID(confirmation_id)
        )
    )


# --------------------------------------------------
# Successful checkout and order lifecycle
# --------------------------------------------------


def test_complete_checkout(
    client,
    headers,
    safe_dish,
    db,
):
    cart = prepare_checkout(
        client,
        headers,
        safe_dish,
    )

    preview = preview_checkout(
        client,
        headers,
    )

    assert preview["status"] == "pending"
    assert preview["approval_count"] == 0
    assert preview["required_approvals"] == 1

    assert preview["cart_id"] == cart["cart_id"]
    assert preview["cart_version"] == cart["version"]

    assert Decimal(
        preview["total_amount"]
    ) == safe_dish.price

    confirmation_id = preview[
        "confirmation_id"
    ]

    approval = assert_status(
        approve_checkout(
            client,
            headers,
            confirmation_id,
        ),
        200,
    )

    assert approval["status"] == "approved"
    assert approval["ready_to_place"] is True

    order = assert_status(
        place_checkout(
            client,
            headers,
            confirmation_id,
        ),
        201,
    )

    assert order["status"] == "placed"
    assert order["cart_id"] == cart["cart_id"]

    assert (
        order["confirmation_id"]
        == confirmation_id
    )

    assert Decimal(
        order["total_amount"]
    ) == safe_dish.price

    assert len(order["items"]) == 1

    assert (
        order["items"][0]["dish_id"]
        == safe_dish.id
    )

    assert order["items"][0]["quantity"] == 1

    db.expire_all()

    confirmation = get_confirmation(
        db,
        confirmation_id,
    )

    assert confirmation.status == "consumed"
    assert confirmation.consumed_at is not None

    stored_cart = db.get(
        Cart,
        UUID(cart["cart_id"]),
    )

    assert stored_cart.status == "ordered"
    assert stored_cart.version == (
        cart["version"] + 1
    )

    assert count_orders(
        db,
        confirmation_id,
    ) == 1

    active_cart = assert_status(
        client.get(
            CART,
            headers=headers,
        ),
        200,
    )

    assert active_cart["cart_id"] is None


def test_order_history_and_details(
    client,
    headers,
    safe_dish,
):
    order = create_completed_checkout(
        client,
        headers,
        safe_dish,
    )

    history = assert_status(
        client.get(
            ORDERS,
            headers=headers,
        ),
        200,
    )

    assert history["total"] == 1
    assert len(history["items"]) == 1

    assert (
        history["items"][0]["id"]
        == order["id"]
    )

    details = assert_status(
        client.get(
            f"{ORDERS}/{order['id']}",
            headers=headers,
        ),
        200,
    )

    assert details["id"] == order["id"]
    assert details["items"] == order["items"]


def test_track_order(
    client,
    headers,
    safe_dish,
):
    order = create_completed_checkout(
        client,
        headers,
        safe_dish,
    )

    tracking = assert_status(
        client.get(
            f"{ORDERS}/{order['id']}/track",
            headers=headers,
        ),
        200,
    )

    assert tracking["order_id"] == order["id"]

    assert tracking["status"] in (
        "placed",
        "confirmed",
    )

    assert tracking["cancellation_allowed"] is True

    assert (
        0
        <= tracking["remaining_minutes"]
        <= order["eta_minutes"]
    )


def test_cancel_order(
    client,
    headers,
    safe_dish,
    db,
):
    order = create_completed_checkout(
        client,
        headers,
        safe_dish,
    )

    cancelled = assert_status(
        client.post(
            f"{ORDERS}/{order['id']}/cancel",
            headers=headers,
            json={
                "reason": "Synthetic test cancellation",
            },
        ),
        200,
    )

    assert cancelled["status"] == "cancelled"

    assert cancelled["cancellation_reason"] == (
        "Synthetic test cancellation"
    )

    stored = db.get(
        Order,
        UUID(order["id"]),
        populate_existing=True,
    )

    assert stored.status == "cancelled"

    tracking = assert_status(
        client.get(
            f"{ORDERS}/{order['id']}/track",
            headers=headers,
        ),
        200,
    )

    assert tracking["status"] == "cancelled"
    assert tracking["remaining_minutes"] == 0
    assert tracking["cancellation_allowed"] is False


def test_repeated_cancellation(
    client,
    headers,
    safe_dish,
):
    order = create_completed_checkout(
        client,
        headers,
        safe_dish,
    )

    path = f"{ORDERS}/{order['id']}/cancel"

    first = assert_status(
        client.post(
            path,
            headers=headers,
            json={"reason": "First cancellation"},
        ),
        200,
    )

    second = assert_status(
        client.post(
            path,
            headers=headers,
            json={"reason": "Second cancellation"},
        ),
        200,
    )

    assert first["id"] == second["id"]
    assert second["status"] == "cancelled"

    assert second["cancellation_reason"] == (
        "First cancellation"
    )


def test_late_cancellation_rejected(
    client,
    headers,
    safe_dish,
    db,
):
    order = create_completed_checkout(
        client,
        headers,
        safe_dish,
    )

    stored = db.get(
        Order,
        UUID(order["id"]),
    )

    stored.created_at = (
        datetime.now(UTC)
        - timedelta(
            minutes=stored.eta_minutes + 1
        )
    )

    db.flush()
    db.commit()

    response = client.post(
        f"{ORDERS}/{order['id']}/cancel",
        headers=headers,
        json={},
    )

    assert response.status_code == 409

    tracking = assert_status(
        client.get(
            f"{ORDERS}/{order['id']}/track",
            headers=headers,
        ),
        200,
    )

    assert tracking["status"] == "delivered"


# --------------------------------------------------
# Approval and replay protection
# --------------------------------------------------


def test_placement_without_approval(
    client,
    headers,
    safe_dish,
    db,
):
    prepare_checkout(
        client,
        headers,
        safe_dish,
    )

    preview = preview_checkout(
        client,
        headers,
    )

    confirmation_id = preview[
        "confirmation_id"
    ]

    response = place_checkout(
        client,
        headers,
        confirmation_id,
    )

    assert response.status_code == 409

    assert count_orders(
        db,
        confirmation_id,
    ) == 0


def test_wrong_approval_password(
    client,
    headers,
    safe_dish,
    db,
):
    prepare_checkout(
        client,
        headers,
        safe_dish,
    )

    preview = preview_checkout(
        client,
        headers,
    )

    confirmation_id = preview[
        "confirmation_id"
    ]

    wrong_password = "IncorrectPassword@123"

    response = approve_checkout(
        client,
        headers,
        confirmation_id,
        password=wrong_password,
    )

    assert response.status_code == 403
    assert wrong_password not in response.text

    confirmation = get_confirmation(
        db,
        confirmation_id,
    )

    assert confirmation.status == "pending"
    assert confirmation.approval_count == 0


def test_approval_requires_password(
    client,
    headers,
    safe_dish,
):
    prepare_checkout(
        client,
        headers,
        safe_dish,
    )

    preview = preview_checkout(
        client,
        headers,
    )

    response = client.post(
        CONFIRM,
        headers=headers,
        json={
            "confirmation_id": (
                preview["confirmation_id"]
            ),
            "approved": True,
            "approval_step": 1,
        },
    )

    assert response.status_code == 422


def test_expired_confirmation(
    client,
    headers,
    safe_dish,
    db,
):
    preview = prepare_approved_checkout(
        client,
        headers,
        safe_dish,
    )

    confirmation_id = preview[
        "confirmation_id"
    ]

    confirmation = get_confirmation(
        db,
        confirmation_id,
    )

    now = datetime.now(UTC)

    confirmation.created_at = (
        now - timedelta(minutes=20)
    )

    confirmation.approved_at = (
        now - timedelta(minutes=19)
    )

    confirmation.expires_at = (
        now - timedelta(minutes=10)
    )

    db.flush()
    db.commit()

    response = place_checkout(
        client,
        headers,
        confirmation_id,
    )

    assert response.status_code == 409

    assert count_orders(
        db,
        confirmation_id,
    ) == 0


def test_new_preview_revokes_old_confirmation(
    client,
    headers,
    safe_dish,
    db,
):
    first = prepare_approved_checkout(
        client,
        headers,
        safe_dish,
    )

    second = preview_checkout(
        client,
        headers,
    )

    assert (
        first["confirmation_id"]
        != second["confirmation_id"]
    )

    stored = get_confirmation(
        db,
        first["confirmation_id"],
    )

    assert stored.status == "revoked"

    response = place_checkout(
        client,
        headers,
        first["confirmation_id"],
    )

    assert response.status_code == 409


def test_confirmation_replay(
    client,
    headers,
    safe_dish,
    db,
):
    preview = prepare_approved_checkout(
        client,
        headers,
        safe_dish,
    )

    confirmation_id = preview[
        "confirmation_id"
    ]

    assert_status(
        place_checkout(
            client,
            headers,
            confirmation_id,
        ),
        201,
    )

    replay = place_checkout(
        client,
        headers,
        confirmation_id,
    )

    assert replay.status_code == 409

    assert count_orders(
        db,
        confirmation_id,
    ) == 1


def test_high_value_requires_two_approvals(
    client,
    headers,
    safe_dish,
    db,
):
    prepare_checkout(
        client,
        headers,
        safe_dish,
        quantity=21,
    )

    preview = preview_checkout(
        client,
        headers,
    )

    assert Decimal(
        preview["total_amount"]
    ) > 2000

    assert preview["required_approvals"] == 2

    confirmation_id = preview[
        "confirmation_id"
    ]

    first = assert_status(
        approve_checkout(
            client,
            headers,
            confirmation_id,
            step=1,
        ),
        200,
    )

    assert first["status"] == "pending"
    assert first["approval_count"] == 1
    assert first["ready_to_place"] is False

    premature = place_checkout(
        client,
        headers,
        confirmation_id,
    )

    assert premature.status_code == 409

    assert count_orders(
        db,
        confirmation_id,
    ) == 0

    duplicate = approve_checkout(
        client,
        headers,
        confirmation_id,
        step=1,
    )

    assert duplicate.status_code == 409

    second = assert_status(
        approve_checkout(
            client,
            headers,
            confirmation_id,
            step=2,
        ),
        200,
    )

    assert second["status"] == "approved"
    assert second["approval_count"] == 2
    assert second["ready_to_place"] is True

    assert_status(
        place_checkout(
            client,
            headers,
            confirmation_id,
        ),
        201,
    )

    assert count_orders(
        db,
        confirmation_id,
    ) == 1


# --------------------------------------------------
# Authentication and ownership
# --------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path", "payload"),
    [
        ("POST", PREVIEW, {}),
        (
            "POST",
            CONFIRM,
            {
                "confirmation_id": str(uuid4()),
                "approved": True,
                "approval_step": 1,
                "password": TEST_PASSWORD,
            },
        ),
        (
            "POST",
            ORDERS,
            {
                "confirmation_id": str(uuid4()),
            },
        ),
        ("GET", ORDERS, None),
        (
            "GET",
            f"{ORDERS}/{uuid4()}",
            None,
        ),
        (
            "GET",
            f"{ORDERS}/{uuid4()}/track",
            None,
        ),
        (
            "POST",
            f"{ORDERS}/{uuid4()}/cancel",
            {},
        ),
    ],
)
def test_authentication_required(
    client,
    method,
    path,
    payload,
):
    kwargs = {}

    if payload is not None:
        kwargs["json"] = payload

    response = client.request(
        method,
        path,
        **kwargs,
    )

    assert response.status_code == 401


def test_cross_user_confirmation(
    client,
    headers,
    safe_dish,
):
    preview = prepare_approved_checkout(
        client,
        headers,
        safe_dish,
    )

    other_headers = register_user(client)

    confirmation_id = preview[
        "confirmation_id"
    ]

    approval = approve_checkout(
        client,
        other_headers,
        confirmation_id,
    )

    assert approval.status_code == 404

    placement = place_checkout(
        client,
        other_headers,
        confirmation_id,
    )

    assert placement.status_code == 404


def test_cross_user_order_isolation(
    client,
    headers,
    safe_dish,
):
    order = create_completed_checkout(
        client,
        headers,
        safe_dish,
    )

    other_headers = register_user(client)

    path = f"{ORDERS}/{order['id']}"

    details = client.get(
        path,
        headers=other_headers,
    )

    assert details.status_code == 404

    tracking = client.get(
        f"{path}/track",
        headers=other_headers,
    )

    assert tracking.status_code == 404

    cancellation = client.post(
        f"{path}/cancel",
        headers=other_headers,
        json={},
    )

    assert cancellation.status_code == 404

    history = assert_status(
        client.get(
            ORDERS,
            headers=other_headers,
        ),
        200,
    )

    assert history["total"] == 0
    assert history["items"] == []


def test_cross_user_address_rejected(
    client,
    headers,
    safe_dish,
):
    prepare_checkout(
        client,
        headers,
        safe_dish,
    )

    other_headers = register_user(client)

    other_address = create_address(
        client,
        other_headers,
    )

    response = client.post(
        PREVIEW,
        headers=headers,
        json={
            "address_id": other_address["id"],
        },
    )

    assert response.status_code == 404


# --------------------------------------------------
# Snapshot integrity and safety revalidation
# --------------------------------------------------


def test_cart_mutation_invalidates_approval(
    client,
    headers,
    safe_dish,
    db,
):
    preview = prepare_approved_checkout(
        client,
        headers,
        safe_dish,
    )

    add_item(
        client,
        headers,
        safe_dish.id,
    )

    confirmation_id = preview[
        "confirmation_id"
    ]

    stored = get_confirmation(
        db,
        confirmation_id,
    )

    assert stored.status == "revoked"

    response = place_checkout(
        client,
        headers,
        confirmation_id,
    )

    assert response.status_code == 409

    assert count_orders(
        db,
        confirmation_id,
    ) == 0


def test_price_change_invalidates_approval(
    client,
    headers,
    safe_dish,
    db,
):
    preview = prepare_approved_checkout(
        client,
        headers,
        safe_dish,
    )

    safe_dish.price += Decimal("10.00")

    db.flush()
    db.commit()

    response = place_checkout(
        client,
        headers,
        preview["confirmation_id"],
    )

    assert response.status_code == 409

    assert count_orders(
        db,
        preview["confirmation_id"],
    ) == 0


def test_restaurant_closure_blocks_placement(
    client,
    headers,
    safe_dish,
    db,
):
    preview = prepare_approved_checkout(
        client,
        headers,
        safe_dish,
    )

    restaurant = db.get(
        Restaurant,
        safe_dish.restaurant_id,
    )

    restaurant.is_open = False

    db.flush()
    db.commit()

    response = place_checkout(
        client,
        headers,
        preview["confirmation_id"],
    )

    assert response.status_code == 409

    error = response.json()["error"]

    assert error["code"] == (
        "CHECKOUT_SAFETY_VIOLATION"
    )

    codes = {
        violation["code"]
        for violation in error["violations"]
    }

    assert "RESTAURANT_CLOSED" in codes


def test_new_allergen_blocks_placement(
    client,
    headers,
    safe_dish,
    db,
):
    preview = prepare_approved_checkout(
        client,
        headers,
        safe_dish,
    )

    safe_dish.allergens = sorted(
        set(safe_dish.allergens)
        | {"peanut"}
    )

    db.flush()
    db.commit()

    response = place_checkout(
        client,
        headers,
        preview["confirmation_id"],
    )

    assert response.status_code == 409

    error = response.json()["error"]

    assert error["code"] == (
        "CHECKOUT_SAFETY_VIOLATION"
    )

    codes = {
        violation["code"]
        for violation in error["violations"]
    }

    assert "ALLERGEN_VIOLATION" in codes


def test_profile_budget_change_blocks_placement(
    client,
    headers,
    safe_dish,
    db,
):
    preview = prepare_approved_checkout(
        client,
        headers,
        safe_dish,
    )

    assert_status(
        client.patch(
            PROFILE,
            headers=headers,
            json={
                "default_budget": "1.00",
            },
        ),
        200,
    )

    response = place_checkout(
        client,
        headers,
        preview["confirmation_id"],
    )

    assert response.status_code == 409

    assert count_orders(
        db,
        preview["confirmation_id"],
    ) == 0


def test_historical_price_preserved(
    client,
    headers,
    safe_dish,
    db,
):
    order = create_completed_checkout(
        client,
        headers,
        safe_dish,
    )

    original_price = safe_dish.price

    safe_dish.price += Decimal("50.00")

    db.flush()
    db.commit()

    details = assert_status(
        client.get(
            f"{ORDERS}/{order['id']}",
            headers=headers,
        ),
        200,
    )

    assert Decimal(
        details["items"][0]["unit_price"]
    ) == original_price

    assert Decimal(
        details["total_amount"]
    ) == original_price

    stored_item = db.scalars(
        select(OrderItem).where(
            OrderItem.order_id
            == UUID(order["id"])
        )
    ).one()

    assert stored_item.unit_price == original_price

    assert Decimal(
        stored_item.dish_snapshot["unit_price"]
    ) == original_price


# --------------------------------------------------
# Atomic transaction rollback
# --------------------------------------------------


def test_atomic_order_rollback(
    client,
    headers,
    safe_dish,
    db,
    monkeypatch,
):
    preview = prepare_approved_checkout(
        client,
        headers,
        safe_dish,
    )

    confirmation_id = preview[
        "confirmation_id"
    ]

    original_mark_cart_ordered = (
        order_service.mark_cart_ordered
    )

    def injected_failure(cart):
        original_mark_cart_ordered(cart)

        raise RuntimeError(
            "Synthetic transaction failure"
        )

    with monkeypatch.context() as patch:
        patch.setattr(
            order_service,
            "mark_cart_ordered",
            injected_failure,
        )

        response = place_checkout(
            client,
            headers,
            confirmation_id,
        )

        assert response.status_code == 500

    db.expire_all()

    assert count_orders(
        db,
        confirmation_id,
    ) == 0

    confirmation = get_confirmation(
        db,
        confirmation_id,
    )

    assert confirmation.status == "approved"
    assert confirmation.consumed_at is None

    cart = db.get(
        Cart,
        UUID(preview["cart_id"]),
    )

    assert cart.status == "active"

    assert cart.version == (
        preview["cart_version"]
    )

    # Verify that the same valid approval can be
    # retried after a failed transaction.
    order = assert_status(
        place_checkout(
            client,
            headers,
            confirmation_id,
        ),
        201,
    )

    assert order["status"] == "placed"

    assert count_orders(
        db,
        confirmation_id,
    ) == 1


# --------------------------------------------------
# Checkout context and input validation
# --------------------------------------------------


def test_preview_without_address(
    client,
    headers,
    safe_dish,
):
    add_item(
        client,
        headers,
        safe_dish.id,
    )

    response = client.post(
        PREVIEW,
        headers=headers,
        json={},
    )

    assert response.status_code == 400


def test_preview_without_cart(
    client,
    headers,
):
    create_address(
        client,
        headers,
    )

    response = client.post(
        PREVIEW,
        headers=headers,
        json={},
    )

    assert response.status_code in (400, 404)


def test_wrong_delivery_city(
    client,
    headers,
    safe_dish,
):
    create_address(
        client,
        headers,
        city="Bengaluru",
        lat=12.9716,
        lng=77.5946,
        postal_code="560001",
    )

    add_item(
        client,
        headers,
        safe_dish.id,
    )

    response = client.post(
        PREVIEW,
        headers=headers,
        json={},
    )

    assert response.status_code == 400


def test_order_payload_price_injection(
    client,
    headers,
):
    response = client.post(
        ORDERS,
        headers=headers,
        json={
            "confirmation_id": str(uuid4()),
            "total_amount": "1.00",
        },
    )

    assert response.status_code == 422


def test_missing_confirmation(
    client,
    headers,
):
    response = place_checkout(
        client,
        headers,
        str(uuid4()),
    )

    assert response.status_code == 404


def test_missing_order(
    client,
    headers,
):
    response = client.get(
        f"{ORDERS}/{uuid4()}",
        headers=headers,
    )

    assert response.status_code == 404
