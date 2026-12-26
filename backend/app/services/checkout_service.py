
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from backend.app.models import OrderConfirmation, User
from backend.app.schemas.checkout import (
    CheckoutConfirmationResponse,
    CheckoutPreviewRequest,
    CheckoutPreviewResponse,
)
from backend.app.services.checkout_snapshot import (
    CheckoutSnapshot,
    build_checkout_snapshot,
)

CONFIRMATION_TTL_MINUTES = 10


class ConfirmationNotFoundError(ValueError):
    """Confirmation does not exist or is not owned."""


class ConfirmationStateError(ValueError):
    """Confirmation is not in an acceptable state."""


class ConfirmationExpiredError(ConfirmationStateError):
    """Confirmation has expired."""


class ConfirmationMismatchError(ConfirmationStateError):
    """Current checkout differs from the preview."""


def utc_now() -> datetime:
    return datetime.now(UTC)


def revoke_previous_confirmations(
    db: Session,
    snapshot: CheckoutSnapshot,
) -> None:
    """Invalidate older previews for this active cart."""

    statement = (
        update(OrderConfirmation)
        .where(
            OrderConfirmation.user_id
            == snapshot.user_id,
            OrderConfirmation.cart_id
            == snapshot.cart_id,
            OrderConfirmation.status.in_(
                ("pending", "approved")
            ),
        )
        .values(status="revoked")
    )

    db.execute(statement)


def create_confirmation(
    db: Session,
    snapshot: CheckoutSnapshot,
) -> OrderConfirmation:
    """Create a pending confirmation.

    Transaction ownership belongs to the caller.
    """

    now = utc_now()

    confirmation = OrderConfirmation(
        user_id=snapshot.user_id,
        cart_id=snapshot.cart_id,
        address_id=snapshot.address_id,
        cart_version=snapshot.cart_version,
        total_amount=snapshot.total_amount,
        snapshot_hash=snapshot.snapshot_hash,
        status="pending",
        required_approvals=(
            snapshot.required_approvals
        ),
        approval_count=0,
        created_at=now,
        expires_at=now + timedelta(
            minutes=CONFIRMATION_TTL_MINUTES
        ),
        approved_at=None,
        consumed_at=None,
    )

    db.add(confirmation)
    db.flush()

    return confirmation


def get_owned_confirmation(
    db: Session,
    user: User,
    confirmation_id: UUID,
    *,
    lock: bool = False,
) -> OrderConfirmation:
    """Retrieve a confirmation scoped to its owner."""

    statement = (
        select(OrderConfirmation)
        .where(
            OrderConfirmation.id
            == confirmation_id,
            OrderConfirmation.user_id
            == user.id,
        )
        .execution_options(
            populate_existing=True
        )
    )

    if lock:
        statement = statement.with_for_update()

    confirmation = db.scalars(
        statement
    ).one_or_none()

    if confirmation is None:
        raise ConfirmationNotFoundError(
            "Order confirmation not found"
        )

    return confirmation


def validate_confirmation_state(
    confirmation: OrderConfirmation,
    *,
    require_approved: bool = False,
) -> None:
    """Reject unusable confirmation states."""

    if confirmation.status == "consumed":
        raise ConfirmationStateError(
            "Confirmation has already been consumed"
        )

    if confirmation.status == "revoked":
        raise ConfirmationStateError(
            "Confirmation has been revoked"
        )

    if confirmation.status not in (
        "pending",
        "approved",
    ):
        raise ConfirmationStateError(
            "Invalid confirmation status"
        )

    if confirmation.expires_at <= utc_now():
        raise ConfirmationExpiredError(
            "Confirmation has expired. "
            "Generate a new order preview."
        )

    if confirmation.required_approvals not in (
        1,
        2,
    ):
        raise ConfirmationStateError(
            "Invalid approval requirement"
        )

    if not (
        0
        <= confirmation.approval_count
        <= confirmation.required_approvals
    ):
        raise ConfirmationStateError(
            "Invalid approval count"
        )

    if confirmation.status == "approved" and (
        confirmation.approval_count
        != confirmation.required_approvals
        or confirmation.approved_at is None
    ):
        raise ConfirmationStateError(
            "Invalid approved confirmation"
        )

    if require_approved and confirmation.status != "approved":
        raise ConfirmationStateError(
            "Explicit user approval is required"
        )


def validate_confirmation_snapshot(
    confirmation: OrderConfirmation,
    snapshot: CheckoutSnapshot,
) -> None:
    """Verify that the current order matches its preview."""

    if confirmation.user_id != snapshot.user_id:
        raise ConfirmationMismatchError(
            "Confirmation user mismatch"
        )

    if confirmation.cart_id != snapshot.cart_id:
        raise ConfirmationMismatchError(
            "Confirmation cart mismatch"
        )

    if (
        confirmation.cart_version
        != snapshot.cart_version
    ):
        raise ConfirmationMismatchError(
            "Cart changed after preview"
        )

    if confirmation.address_id != snapshot.address_id:
        raise ConfirmationMismatchError(
            "Delivery address changed after preview"
        )

    if (
        confirmation.total_amount
        != snapshot.total_amount
    ):
        raise ConfirmationMismatchError(
            "Order total changed after preview"
        )

    if (
        confirmation.required_approvals
        != snapshot.required_approvals
    ):
        raise ConfirmationMismatchError(
            "Approval requirement changed"
        )

    if (
        confirmation.snapshot_hash
        != snapshot.snapshot_hash
    ):
        raise ConfirmationMismatchError(
            "Order details changed after preview"
        )


def build_preview_response(
    snapshot: CheckoutSnapshot,
    confirmation: OrderConfirmation,
) -> CheckoutPreviewResponse:
    if confirmation.required_approvals == 2:
        message = (
            "Review your order carefully. "
            "Two explicit approvals are required "
            "because the total exceeds INR 2000."
        )
    else:
        message = (
            "Review your order and explicitly "
            "confirm before placing it."
        )

    return CheckoutPreviewResponse(
        confirmation_id=confirmation.id,
        cart_id=snapshot.cart_id,
        cart_version=snapshot.cart_version,
        cart=snapshot.cart,
        delivery_address=snapshot.delivery_address,
        subtotal=snapshot.subtotal,
        delivery_fee=snapshot.delivery_fee,
        total_amount=snapshot.total_amount,
        eta_minutes=snapshot.eta_minutes,
        required_approvals=(
            confirmation.required_approvals
        ),
        approval_count=confirmation.approval_count,
        status=confirmation.status,
        expires_at=confirmation.expires_at,
        message=message,
    )


def build_confirmation_response(
    confirmation: OrderConfirmation,
) -> CheckoutConfirmationResponse:
    ready_to_place = (
        confirmation.status == "approved"
        and confirmation.approval_count
        == confirmation.required_approvals
        and confirmation.approved_at is not None
        and confirmation.expires_at > utc_now()
    )

    if ready_to_place:
        message = (
            "Required approvals recorded. "
            "Final checkout validation is required "
            "before order placement."
        )
    elif confirmation.status == "consumed":
        message = "Confirmation already consumed."
    elif confirmation.status == "revoked":
        message = "Confirmation has been revoked."
    elif confirmation.expires_at <= utc_now():
        message = "Confirmation has expired."
    else:
        remaining = (
            confirmation.required_approvals
            - confirmation.approval_count
        )

        message = (
            f"{remaining} explicit approval(s) "
            "still required."
        )

    return CheckoutConfirmationResponse(
        confirmation_id=confirmation.id,
        cart_id=confirmation.cart_id,
        cart_version=confirmation.cart_version,
        total_amount=confirmation.total_amount,
        required_approvals=(
            confirmation.required_approvals
        ),
        approval_count=confirmation.approval_count,
        status=confirmation.status,
        expires_at=confirmation.expires_at,
        ready_to_place=ready_to_place,
        message=message,
    )


def preview_order(
    db: Session,
    user: User,
    request: CheckoutPreviewRequest,
    *,
    commit: bool = True,
    snapshot_validator: Callable[[CheckoutSnapshot], None] | None = None,
) -> CheckoutPreviewResponse:
    """Create an authoritative order preview.

    This operation does not approve or place an order.
    """

    try:
        snapshot = build_checkout_snapshot(
            db=db,
            user=user,
            address_id=request.address_id,
        )

        if snapshot_validator is not None:
            snapshot_validator(snapshot)

        revoke_previous_confirmations(
            db,
            snapshot,
        )

        confirmation = create_confirmation(
            db,
            snapshot,
        )

        response = build_preview_response(
            snapshot,
            confirmation,
        )

        if commit:
            db.commit()

        return response

    except Exception:
        db.rollback()
        raise
