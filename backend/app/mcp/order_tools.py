
from typing import Annotated
from uuid import UUID

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field

from backend.app.mcp.commerce_client import (
    CommerceAPIError,
    CommerceClient,
)
from backend.app.mcp.tool_results import (
    ToolError,
    build_tool_error,
)
from backend.app.schemas.checkout import (
    CheckoutConfirmationResponse,
    CheckoutPreviewRequest,
    CheckoutPreviewResponse,
)
from backend.app.schemas.confirmed_order import (
    ConfirmedOrderRequest,
    ConfirmedOrderResponse,
)
from backend.app.schemas.order import (
    CancelOrderRequest,
    OrderResponse,
    OrderTrackingResponse,
)


class PreviewToolResult(BaseModel):
    success: bool
    preview: CheckoutPreviewResponse | None = None
    user_action_required: bool = False
    message: str | None = None
    error: ToolError | None = None


class OrderToolResult(BaseModel):
    success: bool
    order: OrderResponse | None = None
    error: ToolError | None = None


class PlacementToolResult(OrderToolResult):
    confirmation: CheckoutConfirmationResponse | None = None
    user_action_required: bool = False
    message: str | None = None


class TrackingToolResult(BaseModel):
    success: bool
    tracking: OrderTrackingResponse | None = None
    error: ToolError | None = None


def register_order_tools(
    server: FastMCP,
) -> None:

    @server.tool(
        name="preview_order",
        description=(
            "Generate an order preview for the "
            "authenticated user's active cart. "
            "Validates the delivery address, safety "
            "restrictions, prices and availability. "
            "Returns a pending confirmation ID. "
            "A preview is not user approval. "
            "Present the preview to the user and wait "
            "for explicit approval before calling place_order. "
            "Orders above Rs.2000 require two approvals."
        ),
        structured_output=True,
    )
    async def preview_order(
        address_id: UUID | None = None,
    ) -> PreviewToolResult:

        client = CommerceClient()

        request = CheckoutPreviewRequest(
            address_id=address_id
        )

        try:
            data = await client.post(
                "/checkout/preview",
                json=request.model_dump(
                    mode="json",
                    exclude_none=True,
                ),
            )

            preview = (
                CheckoutPreviewResponse.model_validate(
                    data
                )
            )

            return PreviewToolResult(
                success=True,
                preview=preview,
                user_action_required=True,
                message=(
                    "Show the complete preview to the user. "
                    "Wait for explicit approval before placing "
                    "the order. Do not request passwords in chat."
                ),
            )

        except CommerceAPIError as exc:
            return PreviewToolResult(
                success=False,
                error=build_tool_error(exc),
            )

    @server.tool(
        name="place_order",
        description=(
            "Submit an explicitly approved order using "
            "a valid, unexpired confirmation ID from "
            "preview_order. Only call after the user "
            "has reviewed and explicitly approved the preview. "
            "Use approval_step=1 for the initial approval. "
            "Orders above Rs.2000 require a separate "
            "second explicit approval with approval_step=2. "
            "If user_action_required is true, wait for "
            "that second approval. "
            "Never retry automatically after a timeout."
        ),
        structured_output=True,
    )
    async def place_order(
        confirmation_id: UUID,
        approval_step: Annotated[
            int,
            Field(ge=1, le=2, strict=True),
        ] = 1,
    ) -> PlacementToolResult:

        client = CommerceClient()

        request = ConfirmedOrderRequest(
            confirmation_id=confirmation_id,
            approval_step=approval_step,
        )

        try:
            data = await client.post(
                "/orders/confirmed",
                json=request.model_dump(mode="json"),
            )

            result = ConfirmedOrderResponse.model_validate(
                data
            )

            return PlacementToolResult(
                success=result.order is not None,
                order=result.order,
                confirmation=result.confirmation,
                user_action_required=result.user_action_required,
                message=result.message,
            )

        except CommerceAPIError as exc:
            return PlacementToolResult(
                success=False,
                error=build_tool_error(exc),
            )

    @server.tool(
        name="track_order",
        description=(
            "Retrieve current delivery status, "
            "estimated remaining minutes and "
            "cancellation eligibility for an order "
            "owned by the authenticated user."
        ),
        structured_output=True,
    )
    async def track_order(
        order_id: UUID,
    ) -> TrackingToolResult:

        client = CommerceClient()

        try:
            data = await client.get(
                f"/orders/{order_id}/track"
            )

            return TrackingToolResult(
                success=True,
                tracking=(
                    OrderTrackingResponse.model_validate(
                        data
                    )
                ),
            )

        except CommerceAPIError as exc:
            return TrackingToolResult(
                success=False,
                error=build_tool_error(exc),
            )

    @server.tool(
        name="cancel_order",
        description=(
            "Cancel an eligible order owned by the "
            "authenticated user. "
            "Only call when the user explicitly "
            "requests cancellation. "
            "Orders that have progressed beyond "
            "the cancellable stage are rejected."
        ),
        structured_output=True,
    )
    async def cancel_order(
        order_id: UUID,
        reason: Annotated[
            str | None,
            Field(min_length=1, max_length=500),
        ] = None,
    ) -> OrderToolResult:

        client = CommerceClient()

        request = CancelOrderRequest(
            reason=reason
        )

        try:
            data = await client.post(
                f"/orders/{order_id}/cancel",
                json=request.model_dump(
                    mode="json",
                    exclude_none=True,
                ),
            )

            return OrderToolResult(
                success=True,
                order=OrderResponse.model_validate(
                    data
                ),
            )

        except CommerceAPIError as exc:
            return OrderToolResult(
                success=False,
                error=build_tool_error(exc),
            )
