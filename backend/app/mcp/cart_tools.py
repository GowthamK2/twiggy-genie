
from decimal import Decimal
from typing import Annotated, Literal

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
from backend.app.schemas.auth import (
    AllergenType,
    DietType,
)
from backend.app.schemas.cart import (
    AddCartItemRequest,
    CartResponse,
    UpdateCartItemRequest,
)


class CartToolResult(BaseModel):
    success: bool
    cart: CartResponse | None = None
    error: ToolError | None = None


def invalid_cart_request(
    message: str,
) -> CartToolResult:
    return CartToolResult(
        success=False,
        error=ToolError(
            status_code=400,
            code="INVALID_CART_OPERATION",
            message=message,
        ),
    )


def register_cart_tools(
    server: FastMCP,
) -> None:

    @server.tool(
        name="add_to_cart",
        description=(
            "Modify the authenticated user's cart. "
            "Operation add increases item quantity. "
            "Operation update sets the exact quantity. "
            "Operation remove deletes a dish. "
            "Operation clear abandons the active cart. "
            "Only clear the cart when explicitly "
            "requested by the user. "
            "Always include dietary restrictions, "
            "allergens and the user's total budget "
            "when adding or updating items. "
            "Never weaken existing restrictions. "
            "All changes are validated by the "
            "Commerce API."
        ),
        structured_output=True,
    )
    async def add_to_cart(
        dish_id: Annotated[
            str | None,
            Field(pattern=r"^D[0-9]{4}$"),
        ] = None,
        quantity: Annotated[
            int,
            Field(ge=1, le=99, strict=True),
        ] = 1,
        diet: DietType | None = None,
        exclude_allergens: Annotated[
            list[AllergenType] | None,
            Field(max_length=7),
        ] = None,
        max_total: Annotated[
            Decimal | None,
            Field(
                gt=0,
                max_digits=10,
                decimal_places=2,
            ),
        ] = None,
        operation: Literal[
            "add",
            "update",
            "remove",
            "clear",
        ] = "add",
    ) -> CartToolResult:

        client = CommerceClient()

        if operation != "clear" and dish_id is None:
            return invalid_cart_request(
                "dish_id is required for this operation"
            )

        if operation in {"remove", "clear"} and (
            diet is not None
            or exclude_allergens
            or max_total is not None
        ):
            return invalid_cart_request(
                "Remove and clear do not accept "
                "new safety restrictions"
            )

        if operation == "clear" and dish_id is not None:
            return invalid_cart_request(
                "Clear does not accept a dish_id"
            )

        try:
            if operation == "add":
                request = AddCartItemRequest(
                    dish_id=dish_id,
                    quantity=quantity,
                    diet=diet,
                    exclude_allergens=(
                        exclude_allergens or []
                    ),
                    max_total=max_total,
                )

                data = await client.post(
                    "/cart/items",
                    json=request.model_dump(
                        mode="json",
                        exclude_none=True,
                    ),
                )

            elif operation == "update":
                request = UpdateCartItemRequest(
                    quantity=quantity,
                    diet=diet,
                    exclude_allergens=(
                        exclude_allergens or []
                    ),
                    max_total=max_total,
                )

                data = await client.patch(
                    f"/cart/items/{dish_id}",
                    json=request.model_dump(
                        mode="json",
                        exclude_none=True,
                    ),
                )

            elif operation == "remove":
                data = await client.delete(
                    f"/cart/items/{dish_id}"
                )

            else:
                data = await client.delete(
                    "/cart"
                )

            return CartToolResult(
                success=True,
                cart=CartResponse.model_validate(
                    data
                ),
            )

        except CommerceAPIError as exc:
            return CartToolResult(
                success=False,
                error=build_tool_error(exc),
            )

    @server.tool(
        name="view_cart",
        description=(
            "View the authenticated user's active cart, "
            "items, quantities, total price, "
            "effective safety restrictions and "
            "checkout eligibility. "
            "This operation does not modify the cart."
        ),
        structured_output=True,
    )
    async def view_cart() -> CartToolResult:

        client = CommerceClient()

        try:
            data = await client.get(
                "/cart"
            )

            return CartToolResult(
                success=True,
                cart=CartResponse.model_validate(
                    data
                ),
            )

        except CommerceAPIError as exc:
            return CartToolResult(
                success=False,
                error=build_tool_error(exc),
            )
