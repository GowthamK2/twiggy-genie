
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest

from backend.app.core.config import get_settings
from backend.app.security.passwords import (
    hash_password,
    password_needs_rehash,
    verify_password,
)
from backend.app.security.tokens import (
    TokenValidationError,
    create_access_token,
    decode_access_token,
    get_signing_key,
)


@pytest.fixture(scope="module")
def stored_hash():
    return hash_password("TwiggyTest@123")


def test_argon2id_hash(stored_hash):
    assert stored_hash.startswith("$argon2id$")
    assert stored_hash != "TwiggyTest@123"


def test_correct_password(stored_hash):
    assert verify_password(
        "TwiggyTest@123", stored_hash
    )


def test_wrong_password(stored_hash):
    assert not verify_password(
        "IncorrectPassword", stored_hash
    )


def test_random_salt(stored_hash):
    assert hash_password(
        "TwiggyTest@123"
    ) != stored_hash


def test_invalid_password_hash():
    assert not verify_password(
        "TwiggyTest@123", "invalid-hash"
    )


@pytest.mark.parametrize(
    "password",
    ["short", "a" * 129],
)
def test_invalid_password_length(password):
    with pytest.raises(ValueError):
        hash_password(password)


def test_password_rehash_not_required(stored_hash):
    assert not password_needs_rehash(stored_hash)


def test_token_roundtrip():
    user_id = uuid4()

    token = create_access_token(user_id)

    assert decode_access_token(token) == user_id


def test_token_unique_identifier():
    user_id = uuid4()

    first = create_access_token(user_id)
    second = create_access_token(user_id)

    assert first != second


@pytest.mark.parametrize(
    "token",
    ["", "invalid.token.value", "a" * 4097],
)
def test_invalid_token(token):
    with pytest.raises(TokenValidationError):
        decode_access_token(token)


def make_claims():
    settings = get_settings()
    now = datetime.now(UTC)

    return {
        "sub": str(uuid4()),
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": now,
        "nbf": now,
        "exp": now + timedelta(minutes=60),
        "jti": str(uuid4()),
        "token_type": "access",
    }


def sign_claims(claims):
    return jwt.encode(
        claims,
        get_signing_key(),
        algorithm="HS256",
    )


def test_expired_token():
    claims = make_claims()

    claims["iat"] = datetime.now(UTC) - timedelta(hours=2)
    claims["nbf"] = claims["iat"]
    claims["exp"] = datetime.now(UTC) - timedelta(minutes=1)

    with pytest.raises(TokenValidationError):
        decode_access_token(sign_claims(claims))


def test_future_token():
    claims = make_claims()

    claims["nbf"] = (
        datetime.now(UTC) + timedelta(minutes=10)
    )

    with pytest.raises(TokenValidationError):
        decode_access_token(sign_claims(claims))


@pytest.mark.parametrize(
    ("claim", "value"),
    [
        ("iss", "untrusted-issuer"),
        ("aud", "different-service"),
        ("sub", "not-a-uuid"),
        ("jti", "invalid-token-id"),
        ("token_type", "refresh"),
    ],
)
def test_invalid_claim(claim, value):
    claims = make_claims()
    claims[claim] = value

    with pytest.raises(TokenValidationError):
        decode_access_token(sign_claims(claims))


def test_missing_required_claim():
    claims = make_claims()
    del claims["exp"]

    with pytest.raises(TokenValidationError):
        decode_access_token(sign_claims(claims))


def test_invalid_signature():
    token = jwt.encode(
        make_claims(),
        "different-signing-key-" * 3,
        algorithm="HS256",
    )

    with pytest.raises(TokenValidationError):
        decode_access_token(token)


def test_unsigned_token_rejected():
    token = jwt.encode(
        make_claims(),
        key="",
        algorithm="none",
    )

    with pytest.raises(TokenValidationError):
        decode_access_token(token)


def test_tampered_signature():
    token = create_access_token(uuid4())

    header, payload, signature = token.split(".")

    replacement = (
        "A" if signature[0] != "A" else "B"
    )

    modified = ".".join(
        [
            header,
            payload,
            replacement + signature[1:],
        ]
    )

    with pytest.raises(TokenValidationError):
        decode_access_token(modified)
