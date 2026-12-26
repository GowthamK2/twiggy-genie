
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.session import engine, get_db
from backend.app.main import app
from backend.app.models import (
    Address,
    Cart,
    CartItem,
    Dish,
    OrderConfirmation,
    Restaurant,
    User,
)
from backend.app.schemas.cart import AddCartItemRequest
from backend.app.security.tokens import decode_access_token
from backend.app.services.cart_service import add_cart_item

CART = "/api/v1/cart"
ITEMS = f"{CART}/items"
SIGNUP = "/api/v1/auth/signup"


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
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(
            get_db,
            None,
        )


def register_user(client, **overrides):
    payload = {
        "email": f"cart-{uuid4().hex}@example.com",
        "full_name": "Cart Test User",
        "password": "TwiggyTest@123",
        "diet": "nonveg",
        "allergens": [],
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

    dish = db.scalars(
        statement
    ).first()

    assert dish is not None, (
        "Required catalogue test dish not found"
    )

    return dish


@pytest.fixture
def safe_dish(db):
    return find_dish(
        db,
        Restaurant.is_open.is_(True),
        Restaurant.city == "Chennai",
        Dish.veg_type == "veg",
        Dish.price > 0,
        Dish.price <= 300,
        ~Dish.allergens.overlap(["peanut"]),
    )


def add_item(
    client,
    headers,
    dish_id,
    quantity=1,
    **restrictions,
):
    return client.post(
        ITEMS,
        headers=headers,
        json={
            "dish_id": dish_id,
            "quantity": quantity,
            **restrictions,
        },
    )


def get_cart(client, headers):
    response = client.get(
        CART,
        headers=headers,
    )

    assert response.status_code == 200, response.text

    return response.json()


def assert_success(response):
    assert response.status_code == 200, response.text

    return response.json()


def assert_violation(response, code):
    assert response.status_code == 409, response.text

    error = response.json()["error"]

    assert error["code"] == (
        "CART_SAFETY_VIOLATION"
    )

    codes = {
        violation["code"]
        for violation in error["violations"]
    }

    assert code in codes, error


# --------------------------------------------------
# Cart lifecycle
# --------------------------------------------------


def test_view_empty_cart(client, headers):
    data = get_cart(client, headers)

    assert data["cart_id"] is None
    assert data["version"] == 0
    assert data["items"] == []
    assert data["item_count"] == 0
    assert Decimal(data["total"]) == 0
    assert data["checkout_allowed"] is False


def test_add_valid_dish(
    client, headers, safe_dish
):
    data = assert_success(
        add_item(
            client,
            headers,
            safe_dish.id,
        )
    )

    assert data["cart_id"] is not None
    assert data["item_count"] == 1
    assert data["items"][0]["dish_id"] == safe_dish.id
    assert Decimal(data["total"]) == safe_dish.price
    assert data["checkout_allowed"] is True


def test_repeated_dish_merges_quantity(
    client, headers, safe_dish
):
    first = assert_success(
        add_item(client, headers, safe_dish.id)
    )

    second = assert_success(
        add_item(
            client,
            headers,
            safe_dish.id,
            quantity=2,
        )
    )

    assert second["cart_id"] == first["cart_id"]
    assert len(second["items"]) == 1
    assert second["items"][0]["quantity"] == 3
    assert second["item_count"] == 3
    assert Decimal(second["total"]) == (
        safe_dish.price * 3
    )


def test_update_quantity(
    client, headers, safe_dish
):
    assert_success(
        add_item(client, headers, safe_dish.id)
    )

    response = client.patch(
        f"{ITEMS}/{safe_dish.id}",
        headers=headers,
        json={"quantity": 3},
    )

    data = assert_success(response)

    assert data["item_count"] == 3
    assert Decimal(data["total"]) == (
        safe_dish.price * 3
    )


def test_remove_item(
    client, headers, safe_dish
):
    assert_success(
        add_item(client, headers, safe_dish.id)
    )

    data = assert_success(
        client.delete(
            f"{ITEMS}/{safe_dish.id}",
            headers=headers,
        )
    )

    assert data["items"] == []
    assert data["item_count"] == 0
    assert Decimal(data["total"]) == 0
    assert data["checkout_allowed"] is False


def test_clear_and_create_fresh_cart(
    client, headers, safe_dish, db
):
    first = assert_success(
        add_item(
            client,
            headers,
            safe_dish.id,
            max_total=300,
        )
    )

    cleared = assert_success(
        client.delete(
            CART,
            headers=headers,
        )
    )

    assert cleared["cart_id"] is None
    assert cleared["items"] == []

    old_cart = db.get(
        Cart,
        UUID(first["cart_id"]),
        populate_existing=True,
    )

    assert old_cart.status == "abandoned"

    second = assert_success(
        add_item(client, headers, safe_dish.id)
    )

    assert second["cart_id"] != first["cart_id"]
    assert second["effective_max_total"] is None


# --------------------------------------------------
# Deterministic safety enforcement
# --------------------------------------------------


def test_vegetarian_rejects_nonveg(client, db):
    headers = register_user(
        client,
        diet="veg",
    )

    dish = find_dish(
        db,
        Restaurant.is_open.is_(True),
        Dish.veg_type == "nonveg",
    )

    response = add_item(
        client,
        headers,
        dish.id,
        diet="nonveg",
    )

    assert_violation(
        response,
        "DIET_VIOLATION",
    )


def test_profile_allergen_rejected(client, db):
    headers = register_user(
        client,
        allergens=["peanut"],
    )

    dish = find_dish(
        db,
        Restaurant.is_open.is_(True),
        Dish.allergens.overlap(["peanut"]),
    )

    response = add_item(
        client,
        headers,
        dish.id,
    )

    assert_violation(
        response,
        "ALLERGEN_VIOLATION",
    )


def test_jain_restriction(client, db):
    headers = register_user(
        client,
        diet="jain",
    )

    dish = find_dish(
        db,
        Restaurant.is_open.is_(True),
        Dish.veg_type == "veg",
        Dish.jain_friendly.is_(False),
    )

    response = add_item(
        client,
        headers,
        dish.id,
    )

    assert_violation(
        response,
        "JAIN_VIOLATION",
    )


def test_closed_restaurant_rejected(
    client, headers, db
):
    dish = find_dish(
        db,
        Restaurant.is_open.is_(False),
    )

    response = add_item(
        client,
        headers,
        dish.id,
    )

    assert_violation(
        response,
        "RESTAURANT_CLOSED",
    )


def test_cumulative_budget_rejected(
    client, safe_dish
):
    headers = register_user(
        client,
        default_budget=str(safe_dish.price),
    )

    assert_success(
        add_item(client, headers, safe_dish.id)
    )

    response = add_item(
        client,
        headers,
        safe_dish.id,
    )

    assert_violation(
        response,
        "BUDGET_EXCEEDED",
    )

    assert get_cart(
        client, headers
    )["item_count"] == 1


def test_quantity_overflow(
    client, headers, safe_dish
):
    assert_success(
        add_item(
            client,
            headers,
            safe_dish.id,
            quantity=99,
        )
    )

    response = add_item(
        client,
        headers,
        safe_dish.id,
    )

    assert_violation(
        response,
        "INVALID_QUANTITY",
    )

    assert get_cart(
        client, headers
    )["item_count"] == 99


# --------------------------------------------------
# Persistent conversation restrictions
# --------------------------------------------------


def test_persisted_budget_cannot_be_increased(
    client, headers, safe_dish, db
):
    first = assert_success(
        add_item(
            client,
            headers,
            safe_dish.id,
            max_total=str(safe_dish.price),
        )
    )

    db.expire_all()

    cart = db.get(
        Cart,
        UUID(first["cart_id"]),
    )

    assert cart.max_total == safe_dish.price

    response = add_item(
        client,
        headers,
        safe_dish.id,
        max_total=str(safe_dish.price * 10),
    )

    assert_violation(
        response,
        "BUDGET_EXCEEDED",
    )

    current = get_cart(client, headers)

    assert Decimal(
        current["effective_max_total"]
    ) == safe_dish.price


def test_persisted_diet_cannot_be_weakened(
    client, headers, safe_dish, db
):
    assert_success(
        add_item(
            client,
            headers,
            safe_dish.id,
            diet="veg",
        )
    )

    nonveg = find_dish(
        db,
        Restaurant.is_open.is_(True),
        Restaurant.city == "Chennai",
        Dish.veg_type == "nonveg",
    )

    response = add_item(
        client,
        headers,
        nonveg.id,
        diet="nonveg",
    )

    assert_violation(
        response,
        "DIET_VIOLATION",
    )

    assert get_cart(
        client, headers
    )["allowed_veg_types"] == ["veg"]


def test_persisted_allergen_cannot_be_omitted(
    client, headers, safe_dish, db
):
    assert_success(
        add_item(
            client,
            headers,
            safe_dish.id,
            exclude_allergens=["peanut"],
        )
    )

    unsafe_dish = find_dish(
        db,
        Restaurant.is_open.is_(True),
        Restaurant.city == "Chennai",
        Dish.allergens.overlap(["peanut"]),
    )

    response = add_item(
        client,
        headers,
        unsafe_dish.id,
    )

    assert_violation(
        response,
        "ALLERGEN_VIOLATION",
    )

    assert "peanut" in get_cart(
        client, headers
    )["effective_allergens"]


def test_persisted_jain_requirement(
    client, headers, db
):
    jain_dish = find_dish(
        db,
        Restaurant.is_open.is_(True),
        Restaurant.city == "Chennai",
        Dish.veg_type == "veg",
        Dish.jain_friendly.is_(True),
    )

    assert_success(
        add_item(
            client,
            headers,
            jain_dish.id,
            diet="jain",
        )
    )

    non_jain = find_dish(
        db,
        Restaurant.is_open.is_(True),
        Restaurant.city == "Chennai",
        Dish.veg_type == "veg",
        Dish.jain_friendly.is_(False),
    )

    response = add_item(
        client,
        headers,
        non_jain.id,
        diet="veg",
    )

    assert_violation(
        response,
        "JAIN_VIOLATION",
    )

    assert get_cart(
        client, headers
    )["requires_jain"] is True


def test_policy_survives_item_removal(
    client, headers, safe_dish
):
    assert_success(
        add_item(
            client,
            headers,
            safe_dish.id,
            diet="veg",
            exclude_allergens=["peanut"],
            max_total=300,
        )
    )

    data = assert_success(
        client.delete(
            f"{ITEMS}/{safe_dish.id}",
            headers=headers,
        )
    )

    assert data["items"] == []
    assert data["allowed_veg_types"] == ["veg"]
    assert "peanut" in data["effective_allergens"]
    assert Decimal(
        data["effective_max_total"]
    ) == 300


def test_policy_strengthening_persisted(
    client, headers, safe_dish, db
):
    first = assert_success(
        add_item(
            client,
            headers,
            safe_dish.id,
            quantity=2,
        )
    )

    second = assert_success(
        client.patch(
            f"{ITEMS}/{safe_dish.id}",
            headers=headers,
            json={
                "quantity": 1,
                "diet": "veg",
                "exclude_allergens": ["peanut"],
                "max_total": 300,
            },
        )
    )

    db.expire_all()

    cart = db.get(
        Cart,
        UUID(first["cart_id"]),
    )

    assert cart.allowed_veg_types == ["veg"]
    assert "peanut" in cart.excluded_allergens
    assert cart.max_total == 300
    assert second["version"] > first["version"]


# --------------------------------------------------
# Security and transaction integrity
# --------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path", "payload"),
    [
        ("GET", CART, None),
        (
            "POST",
            ITEMS,
            {"dish_id": "D0001", "quantity": 1},
        ),
        (
            "PATCH",
            f"{ITEMS}/D0001",
            {"quantity": 2},
        ),
        ("DELETE", f"{ITEMS}/D0001", None),
        ("DELETE", CART, None),
    ],
)
def test_authentication_required(
    client, method, path, payload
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


def test_user_cart_isolation(
    client, headers, safe_dish
):
    first = assert_success(
        add_item(
            client,
            headers,
            safe_dish.id,
        )
    )

    other_headers = register_user(client)

    other_cart = get_cart(
        client,
        other_headers,
    )

    assert other_cart["cart_id"] is None

    response = client.delete(
        f"{ITEMS}/{safe_dish.id}",
        headers=other_headers,
    )

    assert response.status_code == 404

    second = assert_success(
        add_item(
            client,
            other_headers,
            safe_dish.id,
            quantity=2,
        )
    )

    assert second["cart_id"] != first["cart_id"]

    assert get_cart(
        client, headers
    )["item_count"] == 1

    assert get_cart(
        client, other_headers
    )["item_count"] == 2


def test_failed_mutation_rolls_back(
    client, headers, safe_dish, db
):
    first = assert_success(
        add_item(
            client,
            headers,
            safe_dish.id,
            max_total=str(safe_dish.price),
        )
    )

    response = add_item(
        client,
        headers,
        safe_dish.id,
        quantity=2,
    )

    assert_violation(
        response,
        "BUDGET_EXCEEDED",
    )

    db.expire_all()

    cart = db.get(
        Cart,
        UUID(first["cart_id"]),
    )

    items = db.scalars(
        select(CartItem).where(
            CartItem.cart_id == cart.id
        )
    ).all()

    assert cart.version == first["version"]
    assert len(items) == 1
    assert items[0].quantity == 1
    assert cart.max_total == safe_dish.price


def test_failed_first_add_creates_no_cart(
    client, safe_dish
):
    headers = register_user(
        client,
        default_budget=str(safe_dish.price),
    )

    response = add_item(
        client,
        headers,
        safe_dish.id,
        quantity=2,
    )

    assert_violation(
        response,
        "BUDGET_EXCEEDED",
    )

    assert get_cart(
        client, headers
    )["cart_id"] is None


def test_cart_version_increments(
    client, headers, safe_dish
):
    first = assert_success(
        add_item(
            client,
            headers,
            safe_dish.id,
        )
    )

    second = assert_success(
        add_item(
            client,
            headers,
            safe_dish.id,
        )
    )

    assert second["version"] == (
        first["version"] + 1
    )

    third = assert_success(
        client.delete(
            f"{ITEMS}/{safe_dish.id}",
            headers=headers,
        )
    )

    assert third["version"] == (
        second["version"] + 1
    )


def test_cross_city_cart_rejected(
    client, headers, safe_dish, db
):
    first = assert_success(
        add_item(
            client,
            headers,
            safe_dish.id,
        )
    )

    other_dish = find_dish(
        db,
        Restaurant.is_open.is_(True),
        Restaurant.city != "Chennai",
    )

    response = add_item(
        client,
        headers,
        other_dish.id,
    )

    assert response.status_code == 400

    current = get_cart(client, headers)

    assert current["version"] == first["version"]
    assert current["item_count"] == 1


@pytest.mark.parametrize(
    "confirmation_status",
    ["pending", "approved"],
)
def test_mutation_revokes_confirmation(
    client,
    headers,
    safe_dish,
    db,
    confirmation_status,
):
    data = assert_success(
        add_item(
            client,
            headers,
            safe_dish.id,
        )
    )

    cart = db.get(
        Cart,
        UUID(data["cart_id"]),
    )

    address = Address(
        user_id=cart.user_id,
        label="Test Home",
        address_line="Synthetic test address",
        city="Chennai",
        lat=13.0827,
        lng=80.2707,
        is_default=True,
    )

    db.add(address)
    db.flush()

    now = datetime.now(UTC)

    confirmation = OrderConfirmation(
        user_id=cart.user_id,
        cart_id=cart.id,
        address_id=address.id,
        cart_version=cart.version,
        total_amount=safe_dish.price,
        snapshot_hash="a" * 64,
        status=confirmation_status,
        required_approvals=1,
        approval_count=(
            1 if confirmation_status == "approved" else 0
        ),
        approved_at=(
            now if confirmation_status == "approved"
            else None
        ),
        created_at=now,
        expires_at=now + timedelta(minutes=10),
    )

    db.add(confirmation)
    db.flush()

    confirmation_id = confirmation.id

    assert_success(
        add_item(
            client,
            headers,
            safe_dish.id,
        )
    )

    db.expire_all()

    stored = db.get(
        OrderConfirmation,
        confirmation_id,
    )

    assert stored.status == "revoked"


# --------------------------------------------------
# Validation and missing resources
# --------------------------------------------------


@pytest.mark.parametrize(
    "payload",
    [
        {"dish_id": "D0001", "quantity": 0},
        {"dish_id": "D0001", "quantity": -1},
        {"dish_id": "D0001", "quantity": 100},
        {"dish_id": "D0001", "quantity": True},
        {"dish_id": "D0001", "quantity": 1.5},
        {"dish_id": "D0001", "diet": "invalid"},
        {
            "dish_id": "D0001",
            "exclude_allergens": ["invalid"],
        },
        {"dish_id": "D0001", "max_total": 0},
        {"dish_id": "D0001", "max_total": -300},
        {"dish_id": "D1", "quantity": 1},
        {
            "dish_id": "D0001",
            "user_id": str(uuid4()),
        },
        {"dish_id": "D0001", "unit_price": 1},
    ],
)
def test_invalid_cart_payload(
    client, headers, payload
):
    response = client.post(
        ITEMS,
        headers=headers,
        json=payload,
    )

    assert response.status_code == 422


def test_missing_dish(client, headers):
    response = add_item(
        client,
        headers,
        "ZZZZZ",
    )

    assert response.status_code == 404


def test_update_missing_cart(client, headers):
    response = client.patch(
        f"{ITEMS}/D0001",
        headers=headers,
        json={"quantity": 2},
    )

    assert response.status_code == 404


def test_remove_missing_item(
    client, headers, safe_dish
):
    assert_success(
        add_item(
            client,
            headers,
            safe_dish.id,
        )
    )

    response = client.delete(
        f"{ITEMS}/ZZZZZ",
        headers=headers,
    )

    assert response.status_code == 404


def test_clear_empty_cart(client, headers):
    data = assert_success(
        client.delete(
            CART,
            headers=headers,
        )
    )

    assert data["cart_id"] is None
    assert data["items"] == []
    assert data["item_count"] == 0


# --------------------------------------------------
# High-value approval threshold
# --------------------------------------------------


def test_high_value_requires_two_approvals(
    client, headers, db
):
    dish = find_dish(
        db,
        Restaurant.is_open.is_(True),
        Dish.price > 100,
    )

    data = assert_success(
        add_item(
            client,
            headers,
            dish.id,
            quantity=21,
        )
    )

    assert Decimal(data["total"]) > 2000
    assert data["required_approvals"] == 2

def test_deferred_cart_add_can_rollback(
    db,
    headers,
    safe_dish,
):
    token = headers["Authorization"].split()[1]

    user_id = decode_access_token(token)

    user = db.get(User, user_id)

    assert user is not None

    response = add_cart_item(
        db,
        user,
        AddCartItemRequest(
            dish_id=safe_dish.id,
            quantity=1,
            diet="veg",
            max_total=300,
        ),
        commit=False,
    )

    assert response.item_count == 1
    assert response.cart_id is not None

    db.rollback()

    remaining = db.scalar(
        select(Cart.id).where(
            Cart.user_id == user_id
        )
    )

    assert remaining is None


def test_deferred_cart_add_can_commit(
    db,
    client,
    headers,
    safe_dish,
):
    token = headers["Authorization"].split()[1]

    user_id = decode_access_token(token)

    user = db.get(User, user_id)

    assert user is not None

    dish_id = safe_dish.id

    response = add_cart_item(
        db,
        user,
        AddCartItemRequest(
            dish_id=dish_id,
            quantity=1,
            diet="veg",
            max_total=300,
        ),
        commit=False,
    )

    assert response.item_count == 1

    db.commit()

    persisted = get_cart(
        client,
        headers,
    )

    assert len(persisted["items"]) == 1

    assert (
        persisted["items"][0]["dish_id"]
        == dish_id
    )

    assert persisted["items"][0]["quantity"] == 1
