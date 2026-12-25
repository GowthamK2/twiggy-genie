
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
    CheckoutPreviewRequest,
    CheckoutPreviewResponse,
    PlaceOrderRequest,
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
            "for approval through the trusted "
            "checkout interface. "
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
                    "Review the order and complete "
                    "the required approvals using "
                    "the trusted checkout interface. "
                    "Do not provide passwords in chat."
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
            "Place an order using a valid confirmation ID "
            "that has already received all required "
            "explicit user approvals. "
            "Never call before user approval. "
            "A confirmation ID alone is insufficient. "
            "Expired, revoked, consumed, unapproved "
            "or modified-cart confirmations are rejected. "
            "Do not retry automatically after a timeout."
        ),
        structured_output=True,
    )
    async def place_order(
        confirmation_id: UUID,
    ) -> OrderToolResult:

        client = CommerceClient()

        request = PlaceOrderRequest(
            confirmation_id=confirmation_id
        )

        try:
            data = await client.post(
                "/orders",
                json=request.model_dump(
                    mode="json"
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
