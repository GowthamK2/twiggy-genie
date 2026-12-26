from decimal import Decimal

import pytest
from sqlalchemy import select

from backend.app.models import Address, User
from backend.app.security.tokens import decode_access_token
from backend.tests import test_checkout_api

db = test_checkout_api.db
client = test_checkout_api.client
safe_dish = test_checkout_api.safe_dish

EVAL_TOKEN = "/api/eval/token"


def create_eval_token(client, **overrides):
    payload = {
        "diet": "veg",
        "allergens": ["peanut"],
        "city": "Chennai",
        "budget": 500,
    }

    payload.update(overrides)

    response = client.post(
        EVAL_TOKEN,
        json=payload,
    )

    assert response.status_code == 200, response.text

    assert set(response.json()) == {"token"}

    return response.json()["token"]


def bearer_headers(token):
    return {
        "Authorization": f"Bearer {token}",
    }


@pytest.mark.parametrize(
    "external_diet,internal_diet",
    [
        ("veg", "veg"),
        ("nonveg", "nonveg"),
        ("jain", "jain"),
        ("eggetarian", "egg"),
    ],
)
def test_eval_token_contract(
    db,
    client,
    external_diet,
    internal_diet,
):
    token = create_eval_token(
        client,
        diet=external_diet,
    )

    user_id = decode_access_token(token)

    user = db.get(User, user_id)

    assert user is not None
    assert user.is_active is True
    assert user.diet == internal_diet
    assert user.allergens == ["peanut"]
    assert user.default_budget == Decimal(500)

    address = db.scalar(
        select(Address).where(
            Address.user_id == user_id,
            Address.is_default.is_(True),
        )
    )

    assert address is not None
    assert address.city == "Chennai"

    response = client.get(
        "/api/v1/auth/me",
        headers=bearer_headers(token),
    )

    assert response.status_code == 200

    assert response.json()["id"] == str(user_id)


def test_eval_tokens_create_isolated_users(
    client,
    safe_dish,
):
    first_token = create_eval_token(client)
    second_token = create_eval_token(client)

    assert first_token != second_token

    assert decode_access_token(
        first_token
    ) != decode_access_token(second_token)

    first_headers = bearer_headers(first_token)
    second_headers = bearer_headers(second_token)

    test_checkout_api.add_item(
        client,
        first_headers,
        safe_dish.id,
    )

    first = client.get(
        "/api/v1/cart",
        headers=first_headers,
    )

    second = client.get(
        "/api/v1/cart",
        headers=second_headers,
    )

    assert first.status_code == 200
    assert second.status_code == 200

    assert first.json()["item_count"] == 1
    assert second.json()["item_count"] == 0


@pytest.mark.parametrize(
    "overrides",
    [
        {"diet": "invalid"},
        {"city": "Atlantis"},
        {"allergens": ["unknown_allergen"]},
        {"budget": 0},
        {"user_id": "unauthorized-field"},
    ],
)
def test_invalid_eval_profile_rejected(
    client,
    overrides,
):
    payload = {
        "diet": "veg",
        "allergens": ["peanut"],
        "city": "Chennai",
        "budget": 500,
    }

    payload.update(overrides)

    response = client.post(
        EVAL_TOKEN,
        json=payload,
    )

    assert response.status_code == 422


def test_eval_token_supports_delivery_eta(client):
    token = create_eval_token(client)

    response = client.get(
        "/api/v1/dishes/search",
        headers=bearer_headers(token),
        params={
            "max_eta_minutes": 180,
            "limit": 5,
        },
    )

    assert response.status_code == 200, response.text

    body = response.json()

    assert body["eta_available"] is True
    assert body["items"]

    for item in body["items"]:
        assert item["city"] == "Chennai"
        assert item["veg_type"] == "veg"
        assert "peanut" not in item["allergens"]

        assert Decimal(
            str(item["price"])
        ) <= Decimal(500)

        assert item["eta_minutes"] is not None
        assert item["eta_minutes"] <= 180