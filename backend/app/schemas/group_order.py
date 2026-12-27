from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from backend.app.schemas.address import CityType
from backend.app.schemas.cart import CartResponse


class GroupCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    city: CityType


class GroupItemResponse(BaseModel):
    dish_id: str
    dish_name: str
    restaurant_name: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal


class GroupMemberResponse(BaseModel):
    name: str
    is_host: bool
    is_you: bool
    shared: bool
    items: list[GroupItemResponse] = Field(
        default_factory=list,
    )
    subtotal: Decimal = Decimal("0.00")


class GroupOrderResponse(BaseModel):
    group_id: UUID
    city: str
    status: Literal["open", "merged", "expired"]
    version: int
    expires_at: datetime
    is_host: bool
    members: list[GroupMemberResponse]
    total: Decimal
    can_merge: bool


class GroupMergeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1, strict=True)


class GroupMergeResponse(BaseModel):
    group: GroupOrderResponse
    cart: CartResponse
