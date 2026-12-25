
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.session import engine, get_db
from backend.app.main import app
from backend.app.models import User
from backend.app.security.passwords import verify_password
from backend.app.security.tokens import create_access_token

AUTH = "/api/v1/auth"
TEST_PASSWORD = "TwiggyTest@123"


@pytest.fixture
def db():
    settings = get_settings()

    assert settings.app_env in {
        "development", "testing"
    }

    assert settings.postgres_host in {
        "localhost", "127.0.0.1"
    }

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


def make_signup_payload():
    return {
        "email": (
            f"test.{uuid4().hex}@example.com"
        ),
        "full_name": "Test User",
        "password": TEST_PASSWORD,
        "diet": "veg",
        "allergens": ["peanut"],
        "default_budget": 300,
    }


@pytest.fixture
def registered_user(client):
    payload = make_signup_payload()

    response = client.post(
        f"{AUTH}/signup",
        json=payload,
    )

    assert response.status_code == 201

    return payload, response.json()


def auth_headers(token):
    return {
        "Authorization": f"Bearer {token}"
    }


def test_signup_success(registered_user):
    payload, result = registered_user

    assert result["user"]["email"] == payload["email"]
    assert result["user"]["diet"] == "veg"
    assert result["user"]["allergens"] == ["peanut"]
    assert result["token_type"] == "bearer"
    assert result["access_token"]


def test_password_not_exposed(registered_user):
    _, result = registered_user

    assert "password" not in result["user"]
    assert "password_hash" not in result["user"]


def test_password_stored_as_hash(db, registered_user):
    _, result = registered_user

    user = db.get(
        User, UUID(result["user"]["id"])
    )

    assert user is not None
    assert user.password_hash != TEST_PASSWORD
    assert user.password_hash.startswith("$argon2id$")

    assert verify_password(
        TEST_PASSWORD,
        user.password_hash,
    )


def test_duplicate_signup(client, registered_user):
    payload, _ = registered_user

    response = client.post(
        f"{AUTH}/signup",
        json=payload,
    )

    assert response.status_code == 409


def test_email_normalization(client):
    payload = make_signup_payload()
    payload["email"] = payload["email"].upper()

    response = client.post(
        f"{AUTH}/signup",
        json=payload,
    )

    assert response.status_code == 201

    assert response.json()["user"]["email"] == (
        payload["email"].lower()
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("email", "invalid-email"),
        ("password", "short"),
        ("full_name", "   "),
        ("diet", "unknown"),
        ("allergens", ["unknown-allergen"]),
        ("default_budget", -100),
        ("default_budget", 0),
        ("is_active", False),
    ],
)
def test_invalid_signup(client, field, value):
    payload = make_signup_payload()
    payload[field] = value

    response = client.post(
        f"{AUTH}/signup",
        json=payload,
    )

    assert response.status_code == 422


def test_login_success(client, registered_user):
    payload, result = registered_user

    response = client.post(
        f"{AUTH}/login",
        json={
            "email": payload["email"],
            "password": TEST_PASSWORD,
        },
    )

    assert response.status_code == 200

    assert response.json()["user"]["id"] == (
        result["user"]["id"]
    )


def test_wrong_password(client, registered_user):
    payload, _ = registered_user

    response = client.post(
        f"{AUTH}/login",
        json={
            "email": payload["email"],
            "password": "WrongPassword123",
        },
    )

    assert response.status_code == 401


def test_unknown_email(client):
    response = client.post(
        f"{AUTH}/login",
        json={
            "email": f"{uuid4().hex}@example.com",
            "password": TEST_PASSWORD,
        },
    )

    assert response.status_code == 401


def test_authenticated_profile(client, registered_user):
    _, result = registered_user

    response = client.get(
        f"{AUTH}/me",
        headers=auth_headers(
            result["access_token"]
        ),
    )

    assert response.status_code == 200

    assert response.json()["id"] == (
        result["user"]["id"]
    )

    assert "password_hash" not in response.json()


def test_missing_token(client):
    response = client.get(f"{AUTH}/me")

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_invalid_token(client):
    response = client.get(
        f"{AUTH}/me",
        headers=auth_headers("invalid.token.value"),
    )

    assert response.status_code == 401


def test_nonexistent_user_token(client):
    token = create_access_token(uuid4())

    response = client.get(
        f"{AUTH}/me",
        headers=auth_headers(token),
    )

    assert response.status_code == 401


def test_disabled_account_login(
    client, db, registered_user
):
    payload, result = registered_user

    user = db.get(
        User, UUID(result["user"]["id"])
    )

    user.is_active = False
    db.commit()

    response = client.post(
        f"{AUTH}/login",
        json={
            "email": payload["email"],
            "password": TEST_PASSWORD,
        },
    )

    assert response.status_code == 401


def test_disabled_account_token(
    client, db, registered_user
):
    _, result = registered_user

    user = db.get(
        User, UUID(result["user"]["id"])
    )

    user.is_active = False
    db.commit()

    response = client.get(
        f"{AUTH}/me",
        headers=auth_headers(
            result["access_token"]
        ),
    )

    assert response.status_code == 401


def test_user_identity_isolation(client):
    first_payload = make_signup_payload()
    second_payload = make_signup_payload()

    second_payload["diet"] = "jain"
    second_payload["allergens"] = ["dairy"]

    first = client.post(
        f"{AUTH}/signup",
        json=first_payload,
    )

    second = client.post(
        f"{AUTH}/signup",
        json=second_payload,
    )

    assert first.status_code == 201
    assert second.status_code == 201

    first = first.json()
    second = second.json()

    assert first["user"]["id"] != second["user"]["id"]

    first_profile = client.get(
        f"{AUTH}/me",
        headers=auth_headers(first["access_token"]),
    )

    second_profile = client.get(
        f"{AUTH}/me",
        headers=auth_headers(second["access_token"]),
    )

    assert first_profile.status_code == 200
    assert second_profile.status_code == 200

    assert first_profile.json()["id"] == first["user"]["id"]
    assert second_profile.json()["id"] == second["user"]["id"]

    assert first_profile.json()["allergens"] == ["peanut"]
    assert second_profile.json()["allergens"] == ["dairy"]
