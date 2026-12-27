from collections.abc import Callable
from typing import TypeVar
from uuid import UUID

from fastapi import APIRouter, HTTPException
from sqlalchemy.orm import Session

from backend.app.schemas.group_order import (
    GroupCreateRequest,
    GroupMergeRequest,
    GroupMergeResponse,
    GroupOrderResponse,
)
from backend.app.security.dependencies import CurrentUser, DatabaseSession
from backend.app.services.cart_service import CartContextError
from backend.app.services.catalogue_service import CatalogueNotFoundError
from backend.app.services.group_order_service import (
    GroupOrderError,
    create_group,
    get_group,
    join_group,
    merge_group,
    share_selection,
)
from backend.app.services.safety_service import SafetyError

router = APIRouter(
    prefix="/groups",
    tags=["Group ordering"],
)

T = TypeVar("T")


def execute(
    db: Session,
    operation: Callable[[], T],
) -> T:
    try:
        return operation()

    except GroupOrderError as exc:
        db.rollback()
        raise HTTPException(
            status_code=exc.status_code,
            detail=str(exc),
        ) from exc

    except (
        SafetyError,
        CartContextError,
        CatalogueNotFoundError,
    ) as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc

    except Exception:
        db.rollback()
        raise


@router.post(
    "",
    response_model=GroupOrderResponse,
    status_code=201,
)
def create(
    request: GroupCreateRequest,
    db: DatabaseSession,
    user: CurrentUser,
):
    return execute(
        db,
        lambda: create_group(db, user, request.city),
    )


@router.post(
    "/{group_id}/join",
    response_model=GroupOrderResponse,
)
def join(
    group_id: UUID,
    db: DatabaseSession,
    user: CurrentUser,
):
    return execute(
        db,
        lambda: join_group(db, user, group_id),
    )


@router.get(
    "/{group_id}",
    response_model=GroupOrderResponse,
)
def view(
    group_id: UUID,
    db: DatabaseSession,
    user: CurrentUser,
):
    return execute(
        db,
        lambda: get_group(db, user, group_id),
    )


@router.put(
    "/{group_id}/selection",
    response_model=GroupOrderResponse,
)
def share(
    group_id: UUID,
    db: DatabaseSession,
    user: CurrentUser,
):
    return execute(
        db,
        lambda: share_selection(db, user, group_id),
    )


@router.post(
    "/{group_id}/merge",
    response_model=GroupMergeResponse,
)
def merge(
    group_id: UUID,
    request: GroupMergeRequest,
    db: DatabaseSession,
    user: CurrentUser,
):
    return execute(
        db,
        lambda: merge_group(
            db,
            user,
            group_id,
            request.expected_version,
        ),
    )
