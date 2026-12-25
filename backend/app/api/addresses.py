
from uuid import UUID

from fastapi import (
    APIRouter,
    HTTPException,
    Response,
    status,
)

from backend.app.schemas.address import (
    AddressCreate,
    AddressResponse,
    AddressUpdate,
)
from backend.app.security.dependencies import (
    CurrentUser,
    DatabaseSession,
)
from backend.app.services.address_service import (
    AddressInUseError,
    AddressNotFoundError,
    create_address,
    delete_address,
    list_addresses,
    update_address,
)

router = APIRouter(
    prefix="/addresses",
    tags=["Delivery Addresses"],
)


@router.get(
    "",
    response_model=list[AddressResponse],
)
def get_addresses(
    db: DatabaseSession,
    current_user: CurrentUser,
):
    return list_addresses(
        db, current_user.id
    )


@router.post(
    "",
    response_model=AddressResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_address(
    payload: AddressCreate,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    return create_address(
        db,
        current_user.id,
        payload,
    )


@router.patch(
    "/{address_id}",
    response_model=AddressResponse,
)
def edit_address(
    address_id: UUID,
    payload: AddressUpdate,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    try:
        return update_address(
            db,
            current_user.id,
            address_id,
            payload,
        )

    except AddressNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail="Address not found",
        ) from exc


@router.delete(
    "/{address_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_address(
    address_id: UUID,
    db: DatabaseSession,
    current_user: CurrentUser,
):
    try:
        delete_address(
            db,
            current_user.id,
            address_id,
        )

    except AddressNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail="Address not found",
        ) from exc

    except AddressInUseError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc

    return Response(status_code=204)
