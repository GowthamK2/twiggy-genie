
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBearer,
)
from sqlalchemy.orm import Session

from backend.app.db.session import get_db
from backend.app.models import User
from backend.app.security.tokens import (
    TokenValidationError,
    decode_access_token,
)

bearer_scheme = HTTPBearer(auto_error=False)

DatabaseSession = Annotated[
    Session,
    Depends(get_db),
]


def unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired authentication",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    db: DatabaseSession,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
) -> User:
    if credentials is None:
        raise unauthorized()

    if credentials.scheme.lower() != "bearer":
        raise unauthorized()

    try:
        user_id = decode_access_token(
            credentials.credentials
        )

    except TokenValidationError as exc:
        raise unauthorized() from exc

    user = db.get(User, user_id)

    if user is None or not user.is_active:
        raise unauthorized()

    return user


CurrentUser = Annotated[
    User,
    Depends(get_current_user),
]

