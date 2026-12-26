from collections.abc import Callable

from sqlalchemy.orm import Session

from backend.app.models import User
from backend.app.schemas.checkout import PlaceOrderRequest
from backend.app.schemas.confirmed_order import (
    ConfirmedOrderRequest,
    ConfirmedOrderResponse,
)
from backend.app.services.approval_service import (
    ApprovalSequenceError,
    record_approval,
)
from backend.app.services.cart_service import lock_user
from backend.app.services.checkout_service import (
    build_confirmation_response,
    get_owned_confirmation,
    validate_confirmation_snapshot,
    validate_confirmation_state,
)
from backend.app.services.checkout_snapshot import (
    CheckoutSnapshot,
    build_checkout_snapshot,
)
from backend.app.services.order_service import place_order


def submit_confirmed_order(
    db: Session,
    user: User,
    request: ConfirmedOrderRequest,
    *,
    commit: bool = True,
    snapshot_validator: (
        Callable[[CheckoutSnapshot], None] | None
    ) = None,
) -> ConfirmedOrderResponse:
    """Process an explicitly authorized checkout step.

    The caller must establish user authorization.
    Never call this automatically from LLM output.
    """

    try:
        locked_user = lock_user(db, user)

        confirmation = get_owned_confirmation(
            db,
            locked_user,
            request.confirmation_id,
            lock=True,
        )

        validate_confirmation_state(
            confirmation
        )

        snapshot = build_checkout_snapshot(
            db,
            locked_user,
            address_id=confirmation.address_id,
        )

        validate_confirmation_snapshot(
            confirmation,
            snapshot,
        )

        if snapshot_validator is not None:
            snapshot_validator(snapshot)

        if confirmation.status == "pending":
            record_approval(
                confirmation,
                request.approval_step,
            )

        elif request.approval_step != 1:
            raise ApprovalSequenceError(
                "Confirmation is already approved"
            )

        db.flush()

        if confirmation.status != "approved":
            response = ConfirmedOrderResponse(
                confirmation=build_confirmation_response(
                    confirmation
                ),
                user_action_required=True,
                message=(
                    "The first approval has been recorded. "
                    "This order requires a separate second "
                    "approval. No order has been placed."
                ),
            )

        else:
            order = place_order(
                db,
                locked_user,
                PlaceOrderRequest(
                    confirmation_id=confirmation.id,
                ),
                commit=False,
            )

            response = ConfirmedOrderResponse(
                order=order,
                confirmation=build_confirmation_response(
                    confirmation
                ),
                user_action_required=False,
                message="Order placed successfully.",
            )

        if commit:
            db.commit()

        return response

    except Exception:
        db.rollback()
        raise