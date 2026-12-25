
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.session import engine, get_db
from backend.app.main import app

PROFILE = "/api/v1/users/me"
ADDRESSES = "/api/v1/addresses"
SIGNUP = "/api/v1/auth/signup"


@pytest.fixture
def client():
    settings = get_settings()

    assert settings.app_env in ("development", "testing")
    assert settings.postgres_host in ("localhost", "127.0.0.1")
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


def register_user(client):
    response = client.post(
        SIGNUP,
        json={
            "email": f"test-{uuid4().hex}@example.com",
            "full_name": "Profile Test User",
            "password": "TwiggyTest@123",
            "diet": "veg",
            "allergens": ["peanut"],
            "default_budget": 300,
        },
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


def address_payload(**overrides):
    payload = {
        "label": "Home",
        "address_line": "Synthetic test address",
        "city": "Chennai",
        "postal_code": "600001",
        "lat": 13.0827,
        "lng": 80.2707,
        "is_default": False,
    }

    payload.update(overrides)

    return payload


def create_address(client, headers, **overrides):
    response = client.post(
        ADDRESSES,
        headers=headers,
        json=address_payload(**overrides),
    )

    assert response.status_code == 201, response.text

    return response.json()


def get_addresses(client, headers):
    response = client.get(
        ADDRESSES,
        headers=headers,
    )

    assert response.status_code == 200

    return response.json()


# PROFILE TESTS


def test_get_profile(client, headers):
    response = client.get(PROFILE, headers=headers)

    assert response.status_code == 200

    data = response.json()

    assert data["diet"] == "veg"
    assert data["allergens"] == ["peanut"]
    assert float(data["default_budget"]) == 300
    assert "password_hash" not in data


def test_update_profile(client, headers):
    response = client.patch(
        PROFILE,
        headers=headers,
        json={
            "full_name": "Updated User",
            "diet": "jain",
            "allergens": ["dairy", "peanut", "dairy"],
            "default_budget": 450,
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["full_name"] == "Updated User"
    assert data["diet"] == "jain"
    assert data["allergens"] == ["dairy", "peanut"]
    assert float(data["default_budget"]) == 450

    saved = client.get(PROFILE, headers=headers).json()

    assert saved == data


def test_partial_profile_update(client, headers):
    response = client.patch(
        PROFILE,
        headers=headers,
        json={"default_budget": 500},
    )

    assert response.status_code == 200

    data = response.json()

    assert data["diet"] == "veg"
    assert data["allergens"] == ["peanut"]
    assert float(data["default_budget"]) == 500


def test_clear_default_budget(client, headers):
    response = client.patch(
        PROFILE,
        headers=headers,
        json={"default_budget": None},
    )

    assert response.status_code == 200
    assert response.json()["default_budget"] is None


def test_clear_allergens(client, headers):
    response = client.patch(
        PROFILE,
        headers=headers,
        json={"allergens": []},
    )

    assert response.status_code == 200
    assert response.json()["allergens"] == []


@pytest.mark.parametrize(
    "payload",
    [
        {"full_name": "   "},
        {"full_name": None},
        {"diet": "unknown"},
        {"diet": None},
        {"allergens": ["unknown"]},
        {"allergens": None},
        {"default_budget": -100},
        {"default_budget": 0},
        {"is_active": False},
        {"password_hash": "injected"},
        {"id": str(uuid4())},
        {"email": "changed@example.com"},
    ],
)
def test_invalid_profile_update(
    client, headers, payload
):
    response = client.patch(
        PROFILE,
        headers=headers,
        json=payload,
    )

    assert response.status_code == 422


def test_profile_requires_authentication(client):
    assert client.get(PROFILE).status_code == 401

    response = client.patch(
        PROFILE,
        json={"diet": "jain"},
    )

    assert response.status_code == 401


def test_profile_isolation(client, headers):
    other_headers = register_user(client)

    response = client.patch(
        PROFILE,
        headers=headers,
        json={"diet": "jain"},
    )

    assert response.status_code == 200

    other = client.get(
        PROFILE,
        headers=other_headers,
    ).json()

    assert other["diet"] == "veg"


# ADDRESS TESTS


def test_empty_address_list(client, headers):
    assert get_addresses(client, headers) == []


def test_first_address_is_default(client, headers):
    address = create_address(client, headers)

    assert address["is_default"] is True
    assert address["city"] == "Chennai"


def test_second_address_not_default(client, headers):
    create_address(client, headers)

    second = create_address(
        client, headers, label="Office"
    )

    assert second["is_default"] is False

    addresses = get_addresses(client, headers)

    assert len(addresses) == 2
    assert sum(a["is_default"] for a in addresses) == 1


def test_create_new_default_address(client, headers):
    first = create_address(client, headers)

    second = create_address(
        client,
        headers,
        label="Office",
        is_default=True,
    )

    addresses = get_addresses(client, headers)

    defaults = [
        a["id"] for a in addresses if a["is_default"]
    ]

    assert defaults == [second["id"]]
    assert first["id"] != second["id"]


def test_switch_default_address(client, headers):
    create_address(client, headers)

    second = create_address(
        client, headers, label="Office"
    )

    response = client.patch(
        f"{ADDRESSES}/{second['id']}",
        headers=headers,
        json={"is_default": True},
    )

    assert response.status_code == 200
    assert response.json()["is_default"] is True

    addresses = get_addresses(client, headers)

    assert sum(a["is_default"] for a in addresses) == 1
    assert addresses[0]["id"] == second["id"]


def test_update_address(client, headers):
    address = create_address(client, headers)

    response = client.patch(
        f"{ADDRESSES}/{address['id']}",
        headers=headers,
        json={"label": "Updated Home"},
    )

    assert response.status_code == 200
    assert response.json()["label"] == "Updated Home"
    assert response.json()["city"] == "Chennai"


def test_delete_address(client, headers):
    address = create_address(client, headers)

    response = client.delete(
        f"{ADDRESSES}/{address['id']}",
        headers=headers,
    )

    assert response.status_code == 204
    assert response.content == b""
    assert get_addresses(client, headers) == []


def test_delete_default_promotes_another(
    client, headers
):
    first = create_address(client, headers)

    second = create_address(
        client, headers, label="Office"
    )

    response = client.delete(
        f"{ADDRESSES}/{first['id']}",
        headers=headers,
    )

    assert response.status_code == 204

    addresses = get_addresses(client, headers)

    assert len(addresses) == 1
    assert addresses[0]["id"] == second["id"]
    assert addresses[0]["is_default"] is True


def test_address_list_isolation(client, headers):
    create_address(client, headers)

    other_headers = register_user(client)

    assert get_addresses(client, other_headers) == []


def test_cross_user_address_update(client, headers):
    address = create_address(client, headers)
    other_headers = register_user(client)

    response = client.patch(
        f"{ADDRESSES}/{address['id']}",
        headers=other_headers,
        json={"label": "Unauthorized"},
    )

    assert response.status_code == 404

    saved = get_addresses(client, headers)

    assert saved[0]["label"] == "Home"


def test_cross_user_address_delete(client, headers):
    address = create_address(client, headers)
    other_headers = register_user(client)

    response = client.delete(
        f"{ADDRESSES}/{address['id']}",
        headers=other_headers,
    )

    assert response.status_code == 404
    assert len(get_addresses(client, headers)) == 1


def test_nonexistent_address(client, headers):
    address_id = uuid4()

    response = client.patch(
        f"{ADDRESSES}/{address_id}",
        headers=headers,
        json={"label": "Missing"},
    )

    assert response.status_code == 404


@pytest.mark.parametrize(
    "overrides",
    [
        {"city": "London"},
        {"lat": 91},
        {"lat": -91},
        {"lng": 181},
        {"lng": -181},
        {"label": "   "},
        {"address_line": ""},
        {"postal_code": "123"},
        {"user_id": str(uuid4())},
    ],
)
def test_invalid_address_creation(
    client, headers, overrides
):
    response = client.post(
        ADDRESSES,
        headers=headers,
        json=address_payload(**overrides),
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    "payload",
    [
        {"label": None},
        {"city": None},
        {"lat": None},
        {"lng": 200},
        {"is_default": None},
        {"user_id": str(uuid4())},
    ],
)
def test_invalid_address_update(
    client, headers, payload
):
    address = create_address(client, headers)

    response = client.patch(
        f"{ADDRESSES}/{address['id']}",
        headers=headers,
        json=payload,
    )

    assert response.status_code == 422


def test_addresses_require_authentication(client):
    address_id = uuid4()

    assert client.get(ADDRESSES).status_code == 401

    assert client.post(
        ADDRESSES,
        json=address_payload(),
    ).status_code == 401

    assert client.patch(
        f"{ADDRESSES}/{address_id}",
        json={"label": "Unauthorized"},
    ).status_code == 401

    assert client.delete(
        f"{ADDRESSES}/{address_id}",
    ).status_code == 401
