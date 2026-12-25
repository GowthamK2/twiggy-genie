
from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

OrderStatus = Literal[
    "placed",
    "confirmed",
    "preparing",
    "out_for_delivery",
    "delivered",
    "cancelled",
]


class OrderItemResponse(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
    )

    id: UUID
    dish_id: str
    restaurant_id: str

    dish_name: str
    restaurant_name: str

    quantity: int = Field(ge=1, le=99)
    unit_price: Decimal = Field(ge=0)
    line_total: Decimal = Field(ge=0)


class OrderResponse(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
    )

    id: UUID
    cart_id: UUID
    confirmation_id: UUID

    status: OrderStatus

    subtotal: Decimal = Field(ge=0)
    delivery_fee: Decimal = Field(ge=0)
    total_amount: Decimal = Field(ge=0)

    delivery_address: dict

    eta_minutes: int = Field(ge=0)

    items: list[OrderItemResponse]

    cancellation_reason: str | None = None

    created_at: datetime
    updated_at: datetime


class OrderListResponse(BaseModel):
    items: list[OrderResponse]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)


class CancelOrderRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    reason: str | None = Field(
        default=None,
        min_length=1,
        max_length=500,
    )


class OrderTrackingResponse(BaseModel):
    order_id: UUID
    status: OrderStatus

    eta_minutes: int = Field(ge=0)
    remaining_minutes: int = Field(ge=0)

    created_at: datetime
    updated_at: datetime

    cancellation_allowed: bool
    message: str
