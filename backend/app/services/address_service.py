
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.models import Address, User
from backend.app.schemas.address import (
    AddressCreate,
    AddressUpdate,
)


class AddressNotFoundError(ValueError):
    """Address does not exist for this user."""


class AddressInUseError(ValueError):
    """Address is referenced by another record."""


def lock_user(db: Session, user_id: UUID):
    statement = (
        select(User.id)
        .where(User.id == user_id)
        .with_for_update()
    )

    db.execute(statement).scalar_one()


def list_addresses(
    db: Session,
    user_id: UUID,
) -> list[Address]:
    statement = (
        select(Address)
        .where(Address.user_id == user_id)
        .order_by(
            Address.is_default.desc(),
            Address.created_at.asc(),
            Address.id.asc(),
        )
    )

    return list(db.scalars(statement).all())


def get_owned_address(
    db: Session,
    user_id: UUID,
    address_id: UUID,
) -> Address:
    statement = select(Address).where(
        Address.id == address_id,
        Address.user_id == user_id,
    )

    address = db.execute(
        statement
    ).scalar_one_or_none()

    if address is None:
        raise AddressNotFoundError(
            "Address not found"
        )

    return address


def clear_default_address(
    db: Session,
    user_id: UUID,
):
    statement = (
        update(Address)
        .where(
            Address.user_id == user_id,
            Address.is_default.is_(True),
        )
        .values(is_default=False)
    )

    db.execute(statement)


def ensure_default_address(
    db: Session,
    user_id: UUID,
):
    db.flush()

    addresses = list_addresses(db, user_id)

    if addresses and not any(
        address.is_default
        for address in addresses
    ):
        addresses[0].is_default = True


def create_address(
    db: Session,
    user_id: UUID,
    payload: AddressCreate,
) -> Address:
    lock_user(db, user_id)

    existing = list_addresses(db, user_id)

    values = payload.model_dump()

    values["is_default"] = (
        payload.is_default or not existing
    )

    if values["is_default"]:
        clear_default_address(db, user_id)

    address = Address(
        user_id=user_id,
        **values,
    )

    db.add(address)
    db.commit()
    db.refresh(address)

    return address


def update_address(
    db: Session,
    user_id: UUID,
    address_id: UUID,
    payload: AddressUpdate,
) -> Address:
    lock_user(db, user_id)

    address = get_owned_address(
        db, user_id, address_id
    )

    changes = payload.model_dump(
        exclude_unset=True,
    )

    if changes.get("is_default") is True:
        clear_default_address(db, user_id)

    for field, value in changes.items():
        setattr(address, field, value)

    ensure_default_address(db, user_id)

    db.commit()
    db.refresh(address)

    return address


def delete_address(
    db: Session,
    user_id: UUID,
    address_id: UUID,
):
    lock_user(db, user_id)

    address = get_owned_address(
        db, user_id, address_id
    )

    try:
        db.delete(address)
        db.flush()

        ensure_default_address(db, user_id)

        db.commit()

    except IntegrityError as exc:
        db.rollback()

        if getattr(
            exc.orig, "sqlstate", None
        ) == "23503":
            raise AddressInUseError(
                "Address is referenced by another record"
            ) from exc

        raise
