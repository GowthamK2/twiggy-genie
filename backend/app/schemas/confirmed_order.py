from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from backend.app.schemas.checkout import (
    CheckoutConfirmationResponse,
)
from backend.app.schemas.order import OrderResponse


class ConfirmedOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation_id: UUID

    approval_step: int = Field(
        default=1,
        ge=1,
        le=2,
        strict=True,
    )


class ConfirmedOrderResponse(BaseModel):
    order: OrderResponse | None = None

    confirmation: CheckoutConfirmationResponse

    user_action_required: bool

    message: str