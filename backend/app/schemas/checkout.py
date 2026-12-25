
from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from backend.app.schemas.cart import CartResponse

ConfirmationStatus = Literal[
    "pending",
    "approved",
    "consumed",
    "revoked",
]


class CheckoutPreviewRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )

    address_id: UUID | None = None


class CheckoutAddressResponse(BaseModel):
    id: UUID
    label: str
    address_line: str
    city: str
    postal_code: str | None = None
    lat: float
    lng: float


class CheckoutPreviewResponse(BaseModel):
    confirmation_id: UUID
    cart_id: UUID
    cart_version: int = Field(ge=1)

    cart: CartResponse
    delivery_address: CheckoutAddressResponse

    subtotal: Decimal = Field(ge=0)
    delivery_fee: Decimal = Field(ge=0)
    total_amount: Decimal = Field(ge=0)

    eta_minutes: int = Field(ge=0)

    required_approvals: int = Field(
        ge=1,
        le=2,
    )

    approval_count: int = Field(
        ge=0,
        le=2,
    )

    status: ConfirmationStatus
    expires_at: datetime

    message: str


class CheckoutConfirmRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )

    confirmation_id: UUID

    approved: Literal[True]

    approval_step: Literal[1, 2]


class CheckoutConfirmationResponse(BaseModel):
    confirmation_id: UUID
    cart_id: UUID
    cart_version: int = Field(ge=1)

    total_amount: Decimal = Field(ge=0)

    required_approvals: int = Field(
        ge=1,
        le=2,
    )

    approval_count: int = Field(
        ge=0,
        le=2,
    )

    status: ConfirmationStatus
    expires_at: datetime

    ready_to_place: bool
    message: str


class PlaceOrderRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )

    confirmation_id: UUID
