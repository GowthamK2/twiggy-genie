
from argon2 import PasswordHasher
from argon2.exceptions import (
    InvalidHashError,
    VerificationError,
    VerifyMismatchError,
)
from argon2.low_level import Type

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128


password_hasher = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)


def validate_password(password: str) -> None:
    """Enforce application password length requirements."""

    if not isinstance(password, str):
        raise TypeError("Password must be a string")

    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(
            "Password must contain at least 8 characters"
        )

    if len(password) > MAX_PASSWORD_LENGTH:
        raise ValueError(
            "Password must not exceed 128 characters"
        )


def hash_password(password: str) -> str:
    """Generate a salted Argon2id password hash."""

    validate_password(password)

    return password_hasher.hash(password)


def verify_password(
    password: str,
    stored_hash: str,
) -> bool:
    """Verify a password without exposing hashing errors."""

    if not isinstance(password, str):
        return False

    if not isinstance(stored_hash, str):
        return False

    if len(password) > MAX_PASSWORD_LENGTH:
        return False

    try:
        return password_hasher.verify(
            stored_hash,
            password,
        )

    except (
        VerifyMismatchError,
        VerificationError,
        InvalidHashError,
    ):
        return False


def password_needs_rehash(stored_hash: str) -> bool:
    """Check whether hashing parameters need upgrading."""

    return password_hasher.check_needs_rehash(
        stored_hash
    )

