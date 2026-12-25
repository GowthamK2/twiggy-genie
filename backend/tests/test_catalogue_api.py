
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.session import engine, get_db
from backend.app.main import app
from backend.app.models import Restaurant

RESTAURANTS = "/api/v1/restaurants"
DISHES = "/api/v1/dishes/search"
SIGNUP = "/api/v1/auth/signup"
ADDRESSES = "/api/v1/addresses"


@pytest.fixture
def client():
    settings = get_settings()

    assert settings.app_env in ("development", "testing")
    assert settings.postgres_host in (
        "localhost", "127.0.0.1"
    )
    assert settings.postgres_db == "twiggy_genie"
    assert settings.postgres_port == 5433

    with engine.connect() as connection:
        transaction = connection.begin()

        db = Session(
            bind=connection,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
        )

        def override_get_db():
            yield db

        app.dependency_overrides[get_db] = override_get_db

        try:
            with TestClient(app) as test_client:
                yield test_client
        finally:
            app.dependency_overrides.pop(get_db, None)
            db.close()

            if transaction.is_active:
                transaction.rollback()


def register_user(client, **overrides):
    payload = {
        "email": f"test-{uuid4().hex}@example.com",
        "full_name": "Catalogue Test User",
        "password": "TwiggyTest@123",
        "diet": "veg",
        "allergens": ["peanut"],
        "default_budget": 300,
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


def search(client, headers, **params):
    response = client.get(
        DISHES,
        headers=headers,
        params={
            "city": "Chennai",
            **params,
        },
    )

    assert response.status_code == 200, response.text

    return response.json()


def create_address(client, headers):
    response = client.post(
        ADDRESSES,
        headers=headers,
        json={
            "label": "Test Home",
            "address_line": "Synthetic test address",
            "city": "Chennai",
            "lat": 13.0827,
            "lng": 80.2707,
            "is_default": True,
        },
    )

    assert response.status_code == 201, response.text

    return response.json()


def test_search_restaurants(client, headers):
    response = client.get(
        RESTAURANTS,
        headers=headers,
        params={"city": "Chennai", "limit": 5},
    )

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == 19
    assert len(data["items"]) == 5

    assert all(
        item["city"] == "Chennai"
        and item["is_open"]
        for item in data["items"]
    )


def test_include_closed_restaurants(client, headers):
    response = client.get(
        RESTAURANTS,
        headers=headers,
        params={
            "city": "Chennai",
            "open_only": False,
            "limit": 100,
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == 20

    assert sum(
        not item["is_open"]
        for item in data["items"]
    ) == 1


def test_restaurant_rating_sort(client, headers):
    response = client.get(
        RESTAURANTS,
        headers=headers,
        params={"city": "Chennai"},
    )

    assert response.status_code == 200

    ratings = [
        item["rating"]
        for item in response.json()["items"]
    ]

    assert ratings == sorted(
        ratings, reverse=True
    )


def test_restaurant_cuisine_filter(client, headers):
    response = client.get(
        RESTAURANTS,
        headers=headers,
        params={
            "city": "Chennai",
            "cuisine": "South Indian",
        },
    )

    assert response.status_code == 200

    items = response.json()["items"]

    assert items

    assert all(
        "south indian" in item["cuisine"].lower()
        for item in items
    )


def test_restaurant_details(client, headers):
    response = client.get(
        f"{RESTAURANTS}/R001",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["id"] == "R001"


def test_missing_restaurant(client, headers):
    response = client.get(
        f"{RESTAURANTS}/ZZZZ",
        headers=headers,
    )

    assert response.status_code == 404


def test_actual_eligible_dishes(client, headers):
    data = search(
        client,
        headers,
        min_spice=3,
        max_price=300,
        limit=100,
    )

    assert data["total"] == 64
    assert len(data["items"]) == 64

    for item in data["items"]:
        assert item["veg_type"] == "veg"
        assert "peanut" not in item["allergens"]
        assert Decimal(item["price"]) <= 300
        assert item["spice_level"] >= 3
        assert item["city"] == "Chennai"


def test_profile_diet_cannot_be_weakened(
    client, headers
):
    data = search(
        client,
        headers,
        diet="nonveg",
        limit=100,
    )

    assert data["items"]

    assert all(
        item["veg_type"] == "veg"
        for item in data["items"]
    )


def test_allergen_union(client, headers):
    data = search(
        client,
        headers,
        exclude_allergens=["dairy", "soy"],
        limit=100,
    )

    excluded = {"peanut", "dairy", "soy"}

    assert set(
        data["effective_allergens"]
    ) == excluded

    assert data["items"]

    assert all(
        excluded.isdisjoint(item["allergens"])
        for item in data["items"]
    )


def test_budget_cannot_be_weakened(client, headers):
    data = search(
        client,
        headers,
        max_price=1000,
    )

    assert Decimal(
        data["effective_max_price"]
    ) == 300

    assert all(
        Decimal(item["price"]) <= 300
        for item in data["items"]
    )


def test_stricter_budget(client, headers):
    data = search(
        client,
        headers,
        max_price=200,
    )

    assert Decimal(
        data["effective_max_price"]
    ) == 200

    assert all(
        Decimal(item["price"]) <= 200
        for item in data["items"]
    )


def test_jain_profile(client):
    headers = register_user(
        client,
        diet="jain",
        default_budget=None,
    )

    data = search(
        client,
        headers,
        diet="nonveg",
        limit=100,
    )

    assert data["items"]

    assert all(
        item["veg_type"] == "veg"
        and item["jain_friendly"]
        for item in data["items"]
    )


def test_price_sort(client, headers):
    data = search(
        client,
        headers,
        sort_by="price_asc",
    )

    prices = [
        Decimal(item["price"])
        for item in data["items"]
    ]

    assert prices == sorted(prices)


def test_pagination(client, headers):
    first = search(
        client, headers, limit=5, offset=0
    )

    second = search(
        client, headers, limit=5, offset=5
    )

    first_ids = {
        item["id"] for item in first["items"]
    }

    second_ids = {
        item["id"] for item in second["items"]
    }

    assert len(first_ids) == 5
    assert len(second_ids) == 5
    assert first_ids.isdisjoint(second_ids)
    assert first["total"] == second["total"]


def test_no_fabricated_eta(client, headers):
    data = search(client, headers)

    assert data["eta_available"] is False

    assert all(
        item["eta_minutes"] is None
        and item["distance_km"] is None
        and item["travel_minutes"] is None
        for item in data["items"]
    )


def test_eta_requires_address(client, headers):
    response = client.get(
        DISHES,
        headers=headers,
        params={
            "city": "Chennai",
            "max_eta_minutes": 30,
        },
    )

    assert response.status_code == 400


def test_eta_with_address(client, headers):
    create_address(client, headers)

    data = search(
        client,
        headers,
        sort_by="eta_asc",
    )

    assert data["eta_available"] is True
    assert data["items"]

    for item in data["items"]:
        assert item["travel_minutes"] >= 5

        assert item["eta_minutes"] == (
            item["prep_minutes"]
            + item["travel_minutes"]
        )

    etas = [
        item["eta_minutes"]
        for item in data["items"]
    ]

    assert etas == sorted(etas)


def test_eta_filter(client, headers):
    create_address(client, headers)

    data = search(
        client,
        headers,
        max_eta_minutes=30,
        limit=100,
    )

    assert data["eta_available"] is True
    assert data["items"]

    assert all(
        item["eta_minutes"] <= 30
        for item in data["items"]
    )


def test_address_city_mismatch(client, headers):
    create_address(client, headers)

    response = client.get(
        DISHES,
        headers=headers,
        params={"city": "Mumbai"},
    )

    assert response.status_code == 400


def test_cross_user_address_rejected(
    client, headers
):
    address = create_address(client, headers)

    other_headers = register_user(client)

    response = client.get(
        DISHES,
        headers=other_headers,
        params={
            "city": "Chennai",
            "address_id": address["id"],
        },
    )

    assert response.status_code == 404


def test_restaurant_menu(client, headers):
    response = client.get(
        f"{RESTAURANTS}/R120/menu",
        headers=headers,
    )

    assert response.status_code == 200

    items = response.json()["items"]

    assert items

    assert all(
        item["restaurant_id"] == "R120"
        and item["veg_type"] == "veg"
        and "peanut" not in item["allergens"]
        for item in items
    )


def test_closed_restaurant_menu(client, headers):
    with Session(engine) as db:
        closed_id = db.scalars(
            select(Restaurant.id).where(
                Restaurant.is_open.is_(False)
            )
        ).first()

    assert closed_id is not None

    response = client.get(
        f"{RESTAURANTS}/{closed_id}/menu",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["total"] == 0


def test_conflicting_restaurant_ids(client, headers):
    response = client.get(
        f"{RESTAURANTS}/R120/menu",
        headers=headers,
        params={"restaurant_id": "R001"},
    )

    assert response.status_code == 400


@pytest.mark.parametrize(
    "params",
    [
        {"min_spice": 6},
        {"min_spice": -1},
        {"max_price": -100},
        {"max_price": 0},
        {"max_eta_minutes": 0},
        {"limit": 101},
        {"offset": -1},
        {"diet": "invalid"},
        {"exclude_allergens": "invalid"},
        {"sort_by": "invalid"},
        {"city": "London"},
    ],
)
def test_invalid_search_parameters(
    client, headers, params
):
    response = client.get(
        DISHES,
        headers=headers,
        params=params,
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    "path",
    [
        RESTAURANTS,
        f"{RESTAURANTS}/R001",
        f"{RESTAURANTS}/R001/menu",
        DISHES,
    ],
)
def test_catalogue_requires_authentication(
    client, path
):
    response = client.get(path)

    assert response.status_code == 401
