
from collections.abc import Callable
from typing import TypeVar

from fastapi import HTTPException
from fastapi.responses import JSONResponse

from backend.app.services.approval_service import (
    ApprovalAuthorizationError,
)
from backend.app.services.cart_service import (
    CartContextError,
    CartNotFoundError,
)
from backend.app.services.catalogue_service import (
    CatalogueNotFoundError,
)
from backend.app.services.checkout_service import (
    ConfirmationNotFoundError,
    ConfirmationStateError,
)
from backend.app.services.checkout_snapshot import (
    CheckoutContextError,
    CheckoutNotFoundError,
)
from backend.app.services.order_service import (
    OrderConflictError,
    OrderNotFoundError,
)
from backend.app.services.safety_service import (
    SafetyError,
)

ResponseType = TypeVar("ResponseType")


def execute_checkout_operation(
    operation: Callable[[], ResponseType],
) -> ResponseType | JSONResponse:
    """Map checkout domain errors to safe HTTP responses."""

    try:
        return operation()

    except SafetyError as exc:
        result = exc.result

        return JSONResponse(
            status_code=409,
            content={
                "error": {
                    "code": "CHECKOUT_SAFETY_VIOLATION",
                    "message": (
                        "Checkout violates "
                        "safety restrictions"
                    ),
                    "violations": [
                        {
                            "code": violation.code,
                            "message": violation.message,
                            "dish_id": violation.dish_id,
                        }
                        for violation in result.violations
                    ],
                    "proposed_subtotal": str(
                        result.subtotal
                    ),
                    "proposed_delivery_fee": str(
                        result.delivery_fee
                    ),
                    "proposed_total": str(
                        result.total
                    ),
                }
            },
        )

    except ApprovalAuthorizationError as exc:
        raise HTTPException(
            status_code=403,
            detail="Approval authorization failed",
        ) from exc

    except (
        ConfirmationNotFoundError,
        CheckoutNotFoundError,
        CartNotFoundError,
        CatalogueNotFoundError,
        OrderNotFoundError,
    ) as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    except (
        ConfirmationStateError,
        OrderConflictError,
    ) as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc

    except (
        CheckoutContextError,
        CartContextError,
    ) as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc
