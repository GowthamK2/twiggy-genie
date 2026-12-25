
from fastapi import APIRouter, Response
from fastapi.responses import JSONResponse

from backend.app.api.checkout_errors import (
    execute_checkout_operation,
)
from backend.app.schemas.approval import (
    TrustedApprovalRequest,
)
from backend.app.schemas.checkout import (
    CheckoutConfirmationResponse,
    CheckoutPreviewRequest,
    CheckoutPreviewResponse,
)
from backend.app.security.dependencies import (
    CurrentUser,
    DatabaseSession,
)
from backend.app.services.approval_service import (
    approve_order,
)
from backend.app.services.checkout_service import (
    preview_order,
)

router = APIRouter(
    prefix="/checkout",
    tags=["Checkout"],
)


@router.post(
    "/preview",
    response_model=CheckoutPreviewResponse,
)
def create_checkout_preview(
    request: CheckoutPreviewRequest,
    db: DatabaseSession,
    user: CurrentUser,
    response: Response,
) -> CheckoutPreviewResponse | JSONResponse:
    """Generate an authoritative checkout preview."""

    response.headers["Cache-Control"] = "no-store"

    result = execute_checkout_operation(
        lambda: preview_order(
            db,
            user,
            request,
        )
    )

    if isinstance(result, JSONResponse):
        result.headers["Cache-Control"] = "no-store"

    return result


@router.post(
    "/confirm",
    response_model=CheckoutConfirmationResponse,
)
def confirm_checkout(
    request: TrustedApprovalRequest,
    db: DatabaseSession,
    user: CurrentUser,
    response: Response,
) -> CheckoutConfirmationResponse | JSONResponse:
    """Record explicit user approval.

    This endpoint is intended for the trusted
    user-facing checkout interface.

    Never expose it as an MCP tool or send
    its password field to an LLM.
    """

    response.headers["Cache-Control"] = "no-store"

    result = execute_checkout_operation(
        lambda: approve_order(
            db,
            user,
            request,
        )
    )

    if isinstance(result, JSONResponse):
        result.headers["Cache-Control"] = "no-store"

    return result
