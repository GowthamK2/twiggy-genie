
from secrets import token_urlsafe

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.models import User
from backend.app.schemas.auth import (
    AuthResponse,
    LoginRequest,
    SignupRequest,
    UserResponse,
)
from backend.app.security.passwords import (
    hash_password,
    password_needs_rehash,
    verify_password,
)
from backend.app.security.tokens import create_access_token


class DuplicateEmailError(ValueError):
    """Raised when an email is already registered."""


class InvalidCredentialsError(ValueError):
    """Raised when authentication fails."""


DUMMY_PASSWORD_HASH = hash_password(token_urlsafe(32))


def get_user_by_email(
    db: Session,
    email: str,
) -> User | None:
    statement = select(User).where(
        User.email == email.strip().lower()
    )

    return db.execute(statement).scalar_one_or_none()


def build_auth_response(user: User) -> AuthResponse:
    settings = get_settings()

    return AuthResponse(
        access_token=create_access_token(user.id),
        expires_in=(
            settings.jwt_access_token_expire_minutes * 60
        ),
        user=UserResponse.model_validate(user),
    )


def register_user(
    db: Session,
    payload: SignupRequest,
) -> AuthResponse:
    existing_user = get_user_by_email(
        db,
        payload.email,
    )

    if existing_user is not None:
        raise DuplicateEmailError(
            "Email is already registered"
        )

    user = User(
        email=payload.email,
        full_name=payload.full_name,
        password_hash=hash_password(
            payload.password.get_secret_value()
        ),
        diet=payload.diet,
        allergens=payload.allergens,
        default_budget=payload.default_budget,
        is_active=True,
    )

    try:
        db.add(user)
        db.flush()
        db.refresh(user)

        response = build_auth_response(user)

        db.commit()

    except IntegrityError as exc:
        db.rollback()

        if (
            getattr(exc.orig, "sqlstate", None) == "23505"
            and get_user_by_email(db, payload.email) is not None
        ):
            raise DuplicateEmailError(
                "Email is already registered"
            ) from exc

        raise

    return response


def authenticate_user(
    db: Session,
    payload: LoginRequest,
) -> AuthResponse:
    user = get_user_by_email(
        db,
        payload.email,
    )

    password = payload.password.get_secret_value()

    stored_hash = (
        user.password_hash
        if user is not None
        else DUMMY_PASSWORD_HASH
    )

    password_valid = verify_password(
        password,
        stored_hash,
    )

    if (
        user is None
        or not password_valid
        or not user.is_active
    ):
        raise InvalidCredentialsError(
            "Invalid email or password"
        )

    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)

        db.commit()
        db.refresh(user)

    return build_auth_response(user)
