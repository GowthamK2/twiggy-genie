
from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path
from fastapi.responses import JSONResponse

from backend.app.schemas.cart import (
    AddCartItemRequest,
    CartResponse,
    UpdateCartItemRequest,
)
from backend.app.security.dependencies import (
    CurrentUser,
    DatabaseSession,
)
from backend.app.services.cart_service import (
    CartContextError,
    CartNotFoundError,
    add_cart_item,
    clear_cart,
    remove_cart_item,
    update_cart_item,
    view_cart,
)
from backend.app.services.catalogue_service import (
    CatalogueNotFoundError,
)
from backend.app.services.safety_service import SafetyError

router = APIRouter(
    prefix="/cart",
    tags=["Cart"],
)

DishId = Annotated[
    str,
    Path(min_length=5, max_length=5),
]


def execute_cart_operation(
    operation: Callable[[], CartResponse],
) -> CartResponse | JSONResponse:
    """Execute a cart operation and map domain errors."""

    try:
        return operation()

    except SafetyError as exc:
        result = exc.result

        return JSONResponse(
            status_code=409,
            content={
                "error": {
                    "code": "CART_SAFETY_VIOLATION",
                    "message": (
                        "Cart operation violates "
                        "safety restrictions"
                    ),
                    "violations": [
                        {
                            "code": violation.code,
                            "message": violation.message,
                            "dish_id": violation.dish_id,
                        }
                        for violation in result.violations
                    ],
                    "proposed_subtotal": str(
                        result.subtotal
                    ),
                    "proposed_delivery_fee": str(
                        result.delivery_fee
                    ),
                    "proposed_total": str(
                        result.total
                    ),
                }
            },
        )

    except (
        CartNotFoundError,
        CatalogueNotFoundError,
    ) as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    except CartContextError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc


@router.get(
    "",
    response_model=CartResponse,
)
def get_cart(
    db: DatabaseSession,
    user: CurrentUser,
) -> CartResponse | JSONResponse:
    """Return the authenticated user's active cart."""

    return execute_cart_operation(
        lambda: view_cart(
            db,
            user,
        )
    )


@router.post(
    "/items",
    response_model=CartResponse,
)
def add_item(
    request: AddCartItemRequest,
    db: DatabaseSession,
    user: CurrentUser,
) -> CartResponse | JSONResponse:
    """Add a dish while enforcing all safety restrictions."""

    return execute_cart_operation(
        lambda: add_cart_item(
            db,
            user,
            request,
        )
    )


@router.patch(
    "/items/{dish_id}",
    response_model=CartResponse,
)
def update_item(
    dish_id: DishId,
    request: UpdateCartItemRequest,
    db: DatabaseSession,
    user: CurrentUser,
) -> CartResponse | JSONResponse:
    """Update the quantity of an existing cart item."""

    return execute_cart_operation(
        lambda: update_cart_item(
            db,
            user,
            dish_id,
            request,
        )
    )


@router.delete(
    "/items/{dish_id}",
    response_model=CartResponse,
)
def remove_item(
    dish_id: DishId,
    db: DatabaseSession,
    user: CurrentUser,
) -> CartResponse | JSONResponse:
    """Remove a dish from the authenticated user's cart."""

    return execute_cart_operation(
        lambda: remove_cart_item(
            db,
            user,
            dish_id,
        )
    )


@router.delete(
    "",
    response_model=CartResponse,
)
def delete_cart(
    db: DatabaseSession,
    user: CurrentUser,
) -> CartResponse | JSONResponse:
    """Explicitly clear and abandon the active cart."""

    return execute_cart_operation(
        lambda: clear_cart(
            db,
            user,
        )
    )
