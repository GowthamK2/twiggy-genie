
from sqlalchemy.orm import Session

from backend.app.models import (
    OrderConfirmation,
    User,
)
from backend.app.schemas.approval import (
    TrustedApprovalRequest,
)
from backend.app.schemas.checkout import (
    CheckoutConfirmationResponse,
)
from backend.app.security.passwords import (
    verify_password,
)
from backend.app.services.cart_service import (
    lock_user,
)
from backend.app.services.checkout_service import (
    ConfirmationStateError,
    build_confirmation_response,
    get_owned_confirmation,
    utc_now,
    validate_confirmation_snapshot,
    validate_confirmation_state,
)
from backend.app.services.checkout_snapshot import (
    build_checkout_snapshot,
)


class ApprovalAuthorizationError(ValueError):
    """User re-authentication failed."""


class ApprovalSequenceError(
    ConfirmationStateError
):
    """Approval step is duplicate or invalid."""


def verify_approval_credentials(
    user: User,
    password: str,
) -> None:
    """Require credentials beyond the bearer token."""

    if not user.is_active:
        raise ApprovalAuthorizationError(
            "Approval authorization failed"
        )

    if not verify_password(
        password,
        user.password_hash,
    ):
        raise ApprovalAuthorizationError(
            "Approval authorization failed"
        )


def validate_approval_sequence(
    confirmation: OrderConfirmation,
    approval_step: int,
) -> None:
    """Reject duplicate, skipped or excessive approvals."""

    validate_confirmation_state(
        confirmation
    )

    if confirmation.status != "pending":
        raise ApprovalSequenceError(
            "Confirmation is not awaiting approval"
        )

    if type(approval_step) is not int:
        raise ApprovalSequenceError(
            "Invalid approval step"
        )

    if confirmation.approval_count >= (
        confirmation.required_approvals
    ):
        raise ApprovalSequenceError(
            "All required approvals are recorded"
        )

    expected_step = (
        confirmation.approval_count + 1
    )

    if approval_step != expected_step:
        raise ApprovalSequenceError(
            f"Expected approval step "
            f"{expected_step}"
        )

    if approval_step > (
        confirmation.required_approvals
    ):
        raise ApprovalSequenceError(
            "Approval requirement exceeded"
        )


def record_approval(
    confirmation: OrderConfirmation,
    approval_step: int,
) -> None:
    """Advance the approval state by exactly one step.

    Internal helper. The caller must first verify
    credentials, ownership and snapshot integrity.
    """

    validate_approval_sequence(
        confirmation,
        approval_step,
    )

    confirmation.approval_count += 1

    if confirmation.approval_count == (
        confirmation.required_approvals
    ):
        confirmation.status = "approved"
        confirmation.approved_at = utc_now()

    else:
        confirmation.status = "pending"
        confirmation.approved_at = None


def approve_order(
    db: Session,
    user: User,
    request: TrustedApprovalRequest,
) -> CheckoutConfirmationResponse:
    """Record a separately authorized checkout approval.

    Never register this operation as an MCP tool.
    """

    try:
        # Serialize operations belonging to this user.
        locked_user = lock_user(
            db,
            user,
        )

        # An ordinary access token is insufficient.
        verify_approval_credentials(
            locked_user,
            request.password.get_secret_value(),
        )

        # Scope confirmation retrieval to its owner.
        confirmation = get_owned_confirmation(
            db=db,
            user=locked_user,
            confirmation_id=(
                request.confirmation_id
            ),
            lock=True,
        )

        # Reject invalid states and repeated steps.
        validate_approval_sequence(
            confirmation,
            request.approval_step,
        )

        # Rebuild current authoritative checkout.
        snapshot = build_checkout_snapshot(
            db=db,
            user=locked_user,
            address_id=confirmation.address_id,
        )

        # Ensure the approved order is the same
        # order that was originally previewed.
        validate_confirmation_snapshot(
            confirmation,
            snapshot,
        )

        # Recheck state and expiry immediately
        # before recording the approval.
        record_approval(
            confirmation,
            request.approval_step,
        )

        db.flush()

        response = build_confirmation_response(
            confirmation
        )

        db.commit()

        return response

    except Exception:
        db.rollback()
        raise
