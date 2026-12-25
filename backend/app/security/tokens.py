
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
from jwt.exceptions import InvalidTokenError

from backend.app.core.config import get_settings


class TokenValidationError(ValueError):
    """Raised when an access token is invalid."""


def get_signing_key() -> str:
    """Return the configured JWT signing secret."""

    settings = get_settings()

    secret = settings.jwt_secret_key.get_secret_value()

    if len(secret.encode("utf-8")) < 32:
        raise RuntimeError(
            "JWT signing secret must be at least 32 bytes"
        )

    if secret == "CHANGE_ME":
        raise RuntimeError(
            "JWT signing secret is not configured"
        )

    if settings.jwt_algorithm != "HS256":
        raise RuntimeError(
            "Unsupported JWT signing algorithm"
        )

    if not 1 <= settings.jwt_access_token_expire_minutes <= 1440:
        raise RuntimeError(
            "Invalid JWT access token expiration"
        )

    return secret


def create_access_token(user_id: UUID) -> str:
    """Create a signed access token for a user."""

    settings = get_settings()
    signing_key = get_signing_key()

    now = datetime.now(UTC)

    expires_at = now + timedelta(
        minutes=settings.jwt_access_token_expire_minutes
    )

    payload = {
        "sub": str(user_id),
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": now,
        "nbf": now,
        "exp": expires_at,
        "jti": str(uuid4()),
        "token_type": "access",
    }

    return jwt.encode(
        payload,
        signing_key,
        algorithm="HS256",
    )


def decode_access_token(token: str) -> UUID:
    """Validate a token and return its authenticated user ID."""

    settings = get_settings()
    signing_key = get_signing_key()

    if not isinstance(token, str):
        raise TokenValidationError("Invalid access token")

    if not token or len(token) > 4096:
        raise TokenValidationError("Invalid access token")

    try:
        payload = jwt.decode(
            token,
            signing_key,
            algorithms=["HS256"],
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            options={
                "require": [
                    "sub",
                    "iss",
                    "aud",
                    "iat",
                    "nbf",
                    "exp",
                    "jti",
                    "token_type",
                ]
            },
        )

        if payload["token_type"] != "access":
            raise TokenValidationError(
                "Invalid token type"
            )

        UUID(payload["jti"])

        return UUID(payload["sub"])

    except (
        InvalidTokenError,
        ValueError,
        TypeError,
        AttributeError,
        KeyError,
    ) as exc:
        raise TokenValidationError(
            "Invalid or expired access token"
        ) from exc
