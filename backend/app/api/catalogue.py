
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from backend.app.schemas.catalogue import (
    DishSearchParams,
    DishSearchResponse,
    RestaurantResponse,
    RestaurantSearchParams,
    RestaurantSearchResponse,
)
from backend.app.security.dependencies import (
    CurrentUser,
    DatabaseSession,
)
from backend.app.services.catalogue_service import (
    CatalogueNotFoundError,
    SearchContextError,
    get_restaurant,
    search_dishes,
    search_restaurants,
)

router = APIRouter(tags=["Commerce Catalogue"])


@router.get(
    "/restaurants",
    response_model=RestaurantSearchResponse,
)
def list_restaurants(
    params: Annotated[RestaurantSearchParams, Query()],
    db: DatabaseSession,
    current_user: CurrentUser,
) -> RestaurantSearchResponse:
    return search_restaurants(db, params)


@router.get(
    "/restaurants/{restaurant_id}",
    response_model=RestaurantResponse,
)
def restaurant_details(
    restaurant_id: str,
    db: DatabaseSession,
    current_user: CurrentUser,
) -> RestaurantResponse:
    try:
        restaurant = get_restaurant(
            db, restaurant_id
        )

        return RestaurantResponse.model_validate(
            restaurant
        )

    except CatalogueNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


def execute_dish_search(
    db: DatabaseSession,
    current_user: CurrentUser,
    params: DishSearchParams,
) -> DishSearchResponse:
    try:
        return search_dishes(
            db,
            current_user,
            params,
        )

    except CatalogueNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    except SearchContextError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get(
    "/dishes/search",
    response_model=DishSearchResponse,
)
def find_dishes(
    params: Annotated[DishSearchParams, Query()],
    db: DatabaseSession,
    current_user: CurrentUser,
) -> DishSearchResponse:
    return execute_dish_search(
        db,
        current_user,
        params,
    )


@router.get(
    "/restaurants/{restaurant_id}/menu",
    response_model=DishSearchResponse,
)
def restaurant_menu(
    restaurant_id: str,
    params: Annotated[DishSearchParams, Query()],
    db: DatabaseSession,
    current_user: CurrentUser,
) -> DishSearchResponse:
    try:
        restaurant = get_restaurant(
            db, restaurant_id
        )

    except CatalogueNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    if (
        params.restaurant_id is not None
        and params.restaurant_id != restaurant_id
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Conflicting restaurant identifiers",
        )

    if (
        params.city is not None
        and params.city != restaurant.city
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Restaurant does not match selected city",
        )

    menu_params = params.model_copy(
        update={
            "restaurant_id": restaurant_id,
            "city": restaurant.city,
        }
    )

    return execute_dish_search(
        db,
        current_user,
        menu_params,
    )
