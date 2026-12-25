
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from backend.app.schemas.auth import AllergenType, DietType


class CartRestrictions(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    diet: DietType | None = None

    exclude_allergens: list[AllergenType] = Field(
        default_factory=list,
        max_length=7,
    )

    max_total: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=10,
        decimal_places=2,
    )


class AddCartItemRequest(CartRestrictions):
    dish_id: str = Field(
        min_length=5,
        max_length=5,
    )

    quantity: int = Field(
        default=1,
        ge=1,
        le=99,
        strict=True,
    )


class UpdateCartItemRequest(CartRestrictions):
    quantity: int = Field(
        ge=1,
        le=99,
        strict=True,
    )


class CartItemResponse(BaseModel):
    dish_id: str
    dish_name: str

    restaurant_id: str
    restaurant_name: str

    city: str
    veg_type: str
    jain_friendly: bool
    allergens: list[str]

    quantity: int
    unit_price: Decimal
    line_total: Decimal

    restaurant_open: bool


class CartViolationResponse(BaseModel):
    code: str
    message: str
    dish_id: str | None = None


class CartResponse(BaseModel):
    cart_id: UUID | None = None
    version: int = 0

    items: list[CartItemResponse] = Field(
        default_factory=list,
    )

    item_count: int = 0

    subtotal: Decimal = Decimal("0.00")
    delivery_fee: Decimal = Decimal("0.00")
    total: Decimal = Decimal("0.00")

    effective_max_total: Decimal | None = None

    effective_allergens: list[str] = Field(
        default_factory=list,
    )

    allowed_veg_types: list[str] = Field(
        default_factory=list,
    )

    requires_jain: bool = False

    checkout_allowed: bool = False
    required_approvals: int = 0

    violations: list[CartViolationResponse] = Field(
        default_factory=list,
    )
