
from fastapi import APIRouter

from backend.app.schemas.auth import UserResponse
from backend.app.schemas.profile import ProfileUpdate
from backend.app.security.dependencies import (
    CurrentUser,
    DatabaseSession,
)

router = APIRouter(
    prefix="/users",
    tags=["User Profile"],
)


@router.get(
    "/me",
    response_model=UserResponse,
)
def get_profile(
    current_user: CurrentUser,
):
    return current_user


@router.patch(
    "/me",
    response_model=UserResponse,
)
def update_profile(
    payload: ProfileUpdate,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    changes = payload.model_dump(
        exclude_unset=True,
    )

    for field, value in changes.items():
        setattr(current_user, field, value)

    db.commit()
    db.refresh(current_user)

    return current_user
