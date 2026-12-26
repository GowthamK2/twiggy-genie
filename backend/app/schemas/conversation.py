from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from backend.app.schemas.auth import (
    AllergenType,
    DietType,
)
from backend.app.schemas.cart import CartResponse
from backend.app.schemas.checkout import (
    CheckoutConfirmationResponse,
    CheckoutPreviewResponse,
)
from backend.app.schemas.order import OrderResponse

ConversationStatus = Literal[
    "active",
    "archived",
]

MessageRole = Literal[
    "human",
    "ai",
    "tool",
]


class ConversationCreate(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    title: str = Field(
        default="New conversation",
        min_length=1,
        max_length=150,
    )


class ConversationUpdate(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    title: str = Field(
        min_length=1,
        max_length=150,
    )


class ConversationRestrictions(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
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


class RecentRecommendation(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )

    dish_id: str = Field(
        pattern=r"^D[0-9]{4}$",
    )

    name: str = Field(
        min_length=1,
        max_length=255,
    )

    price: Decimal = Field(
        ge=0,
        max_digits=10,
        decimal_places=2,
    )


class ConversationContext(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )

    city: Literal[
        "Bengaluru",
        "Mumbai",
        "Delhi",
        "Hyderabad",
        "Chennai",
        "Pune",
    ] | None = None

    needs_clarification: bool = False

    min_spice: int = Field(
        default=0,
        ge=0,
        le=5,
    )

    max_eta_minutes: int | None = Field(
        default=None,
        ge=1,
        le=180,
    )

    restrictions: ConversationRestrictions = Field(
        default_factory=ConversationRestrictions,
    )

    recent_recommendations: list[
        RecentRecommendation
    ] = Field(
        default_factory=list,
        max_length=100,
    )
    recommendation_order_verified: bool = False
    pending_confirmation_id: UUID | None = None

    pending_confirmation_version: int | None = Field(
        default=None,
        ge=1,
    )

    pending_approval_step: int = Field(
        default=1,
        ge=1,
        le=2,
    )


class ConversationResponse(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
    )

    id: UUID
    title: str
    status: ConversationStatus
    version: int = Field(ge=1)
    created_at: datetime
    updated_at: datetime


class ConversationListResponse(BaseModel):
    items: list[ConversationResponse]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)


class ConversationMessageResponse(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
    )

    id: UUID
    conversation_id: UUID
    sequence: int = Field(ge=1)
    role: MessageRole
    payload: dict[str, Any]
    created_at: datetime


class ConversationHistoryResponse(BaseModel):
    conversation: ConversationResponse
    messages: list[ConversationMessageResponse]


class ChatRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    conversation_id: UUID | None = None

    expected_version: int | None = Field(
        default=None,
        ge=1,
        strict=True,
    )

    message: str = Field(
        min_length=1,
        max_length=4000,
    )


class StoredMessage(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )

    role: MessageRole
    payload: dict[str, Any]



class ChatExecutionMetrics(BaseModel):
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    model_calls_with_usage: int = Field(default=0, ge=0)

    iteration_count: int = Field(ge=0)
    tool_call_count: int = Field(ge=0)
    stop_reason: str


class ChatResponse(BaseModel):
    order: OrderResponse | None = None
    conversation: ConversationResponse
    response: str
    execution: ChatExecutionMetrics

    cart: CartResponse | None = None

    checkout_preview: CheckoutPreviewResponse | None = None

    checkout_confirmation: CheckoutConfirmationResponse | None = None

    recommendations: list[RecentRecommendation] = Field(
        default_factory=list,
        max_length=20,
    )
