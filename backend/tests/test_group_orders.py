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
from backend.app.models import Dish, GroupOrder, Restaurant

GROUPS = "/api/v1/groups"
CART = "/api/v1/cart"


@pytest.fixture
def db():
    settings = get_settings()

    assert settings.app_env in ("development", "testing")
    assert settings.postgres_host in ("localhost", "127.0.0.1")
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

    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def dishes(db):
    rows = db.scalars(
        select(Dish)
        .join(
            Restaurant,
            Dish.restaurant_id == Restaurant.id,
        )
        .where(
            Restaurant.city == "Chennai",
            Restaurant.is_open.is_(True),
            Dish.veg_type == "veg",
            Dish.price > 0,
            Dish.price <= 300,
        )
        .order_by(Dish.id)
        .limit(2)
    ).all()

    assert len(rows) == 2
    return rows


def success(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def account(client, **overrides):
    payload = {
        "email": f"group-{uuid4().hex}@example.com",
        "full_name": "Group Test Member",
        "password": "TwiggyTest@123",
        "diet": "nonveg",
        "allergens": [],
        "default_budget": None,
    }
    payload.update(overrides)

    data = success(
        client.post("/api/v1/auth/signup", json=payload),
        201,
    )

    return {
        "Authorization": f"Bearer {data['access_token']}",
    }


def create(client, headers, city="Chennai"):
    return success(
        client.post(
            GROUPS,
            headers=headers,
            json={"city": city},
        ),
        201,
    )


def join(client, headers, group_id):
    return success(
        client.post(
            f"{GROUPS}/{group_id}/join",
            headers=headers,
        )
    )


def add(client, headers, dish_id, quantity=1):
    return success(
        client.post(
            f"{CART}/items",
            headers=headers,
            json={
                "dish_id": dish_id,
                "quantity": quantity,
            },
        )
    )


def share(client, headers, group_id):
    return success(
        client.put(
            f"{GROUPS}/{group_id}/selection",
            headers=headers,
        )
    )


def view_cart(client, headers):
    return success(
        client.get(CART, headers=headers)
    )


def merge(client, headers, group_id, version):
    return client.post(
        f"{GROUPS}/{group_id}/merge",
        headers=headers,
        json={"expected_version": version},
    )


def test_group_membership_and_roles(client):
    host = account(client)
    guest = account(client)

    group = create(client, host)
    group_id = group["group_id"]

    assert group["is_host"]
    assert len(group["members"]) == 1

    assert client.get(
        f"{GROUPS}/{group_id}"
    ).status_code == 401

    assert client.get(
        f"{GROUPS}/{group_id}",
        headers=guest,
    ).status_code == 404

    joined = join(client, guest, group_id)
    assert len(joined["members"]) == 2
    assert not joined["is_host"]

    repeated = join(client, guest, group_id)
    assert len(repeated["members"]) == 2
    assert repeated["version"] == joined["version"]

    assert merge(
        client, guest, group_id, joined["version"]
    ).status_code == 403


def test_group_merge_no_duplicates(client, dishes):
    host = account(client)
    guest = account(client)

    group_id = create(client, host)["group_id"]
    join(client, guest, group_id)

    dish = dishes[0]

    add(client, host, dish.id)
    add(client, guest, dish.id)

    share(client, host, group_id)
    ready = share(client, guest, group_id)

    assert Decimal(ready["total"]) == dish.price * 2

    result = success(
        merge(client, host, group_id, ready["version"])
    )

    assert result["group"]["status"] == "merged"
    assert result["cart"]["items"][0]["quantity"] == 2
    assert view_cart(client, guest)["items"][0]["quantity"] == 1

    assert merge(
        client, host, group_id, result["group"]["version"]
    ).status_code == 409

    assert view_cart(client, host)["items"][0]["quantity"] == 2


def test_stale_guest_selection(client, dishes):
    host = account(client)
    guest = account(client)

    group_id = create(client, host)["group_id"]
    join(client, guest, group_id)

    add(client, guest, dishes[0].id)
    share(client, host, group_id)
    ready = share(client, guest, group_id)

    add(client, guest, dishes[0].id)

    assert merge(
        client, host, group_id, ready["version"]
    ).status_code == 409

    assert view_cart(client, host)["items"] == []

    refreshed = share(client, guest, group_id)

    result = success(
        merge(client, host, group_id, refreshed["version"])
    )

    assert result["cart"]["items"][0]["quantity"] == 2


def test_stale_group_version(client, dishes):
    host = account(client)
    guest = account(client)

    group_id = create(client, host)["group_id"]
    join(client, guest, group_id)

    original = share(client, host, group_id)

    add(client, guest, dishes[0].id)
    share(client, guest, group_id)

    assert merge(
        client, host, group_id, original["version"]
    ).status_code == 409

    assert view_cart(client, host)["items"] == []


def test_budget_failure_rolls_back_group_merge(client, dishes):
    host = account(
        client,
        default_budget=str(dishes[0].price),
    )
    guest = account(client)

    group_id = create(client, host)["group_id"]
    join(client, guest, group_id)

    add(client, guest, dishes[0].id)
    add(client, guest, dishes[1].id)

    share(client, host, group_id)
    ready = share(client, guest, group_id)

    assert merge(
        client, host, group_id, ready["version"]
    ).status_code == 409

    assert view_cart(client, host)["items"] == []
    assert len(view_cart(client, guest)["items"]) == 2

    current = success(
        client.get(
            f"{GROUPS}/{group_id}",
            headers=host,
        )
    )
    assert current["status"] == "open"


def test_group_city_mismatch(client, dishes):
    host = account(client)

    group_id = create(
        client, host, city="Bengaluru"
    )["group_id"]

    add(client, host, dishes[0].id)

    assert client.put(
        f"{GROUPS}/{group_id}/selection",
        headers=host,
    ).status_code == 409


def test_expired_invitation(client, db):
    host = account(client)
    guest = account(client)

    group_id = create(client, host)["group_id"]

    group = db.get(GroupOrder, UUID(group_id))
    group.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()

    assert client.post(
        f"{GROUPS}/{group_id}/join",
        headers=guest,
    ).status_code == 409

    result = success(
        client.get(
            f"{GROUPS}/{group_id}",
            headers=host,
        )
    )

    assert result["status"] == "expired"
