
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models import Address, Dish, Restaurant, User
from backend.app.schemas.catalogue import (
    DishResponse,
    DishSearchParams,
    DishSearchResponse,
    DishSearchResult,
    RestaurantResponse,
    RestaurantSearchParams,
    RestaurantSearchResponse,
)
from backend.app.services.eta_service import estimate_delivery
from backend.app.services.safety_service import build_safety_policy


class CatalogueNotFoundError(ValueError):
    """Requested catalogue resource was not found."""


class SearchContextError(ValueError):
    """Required search context is unavailable."""


def search_restaurants(
    db: Session,
    params: RestaurantSearchParams,
) -> RestaurantSearchResponse:
    statement = select(Restaurant)

    if params.city:
        statement = statement.where(
            Restaurant.city == params.city
        )

    if params.query:
        statement = statement.where(
            Restaurant.name.icontains(
                params.query,
                autoescape=True,
            )
        )

    if params.cuisine:
        statement = statement.where(
            Restaurant.cuisine.icontains(
                params.cuisine,
                autoescape=True,
            )
        )

    if params.open_only:
        statement = statement.where(
            Restaurant.is_open.is_(True)
        )

    statement = statement.where(
        Restaurant.rating >= params.min_rating
    )

    if params.price_band is not None:
        statement = statement.where(
            Restaurant.price_band == params.price_band
        )

    total = db.scalar(
        select(func.count()).select_from(
            statement.subquery()
        )
    ) or 0

    statement = (
        statement.order_by(
            Restaurant.rating.desc(),
            Restaurant.id.asc(),
        )
        .offset(params.offset)
        .limit(params.limit)
    )

    restaurants = db.scalars(statement).all()

    return RestaurantSearchResponse(
        items=[
            RestaurantResponse.model_validate(restaurant)
            for restaurant in restaurants
        ],
        total=total,
        limit=params.limit,
        offset=params.offset,
    )


def get_restaurant(
    db: Session,
    restaurant_id: str,
) -> Restaurant:
    restaurant = db.get(Restaurant, restaurant_id)

    if restaurant is None:
        raise CatalogueNotFoundError(
            "Restaurant not found"
        )

    return restaurant


def get_dish(
    db: Session,
    dish_id: str,
) -> Dish:
    dish = db.get(Dish, dish_id)

    if dish is None:
        raise CatalogueNotFoundError(
            "Dish not found"
        )

    return dish


def resolve_address(
    db: Session,
    user: User,
    params: DishSearchParams,
) -> Address | None:
    statement = select(Address).where(
        Address.user_id == user.id
    )

    if params.address_id is not None:
        statement = statement.where(
            Address.id == params.address_id
        )
    else:
        statement = statement.where(
            Address.is_default.is_(True)
        )

    address = db.execute(
        statement
    ).scalar_one_or_none()

    if params.address_id is not None and address is None:
        raise CatalogueNotFoundError(
            "Address not found"
        )

    if (
        address is not None
        and params.city is not None
        and address.city != params.city
    ):
        raise SearchContextError(
            "Selected city does not match delivery address"
        )

    return address


def search_dishes(
    db: Session,
    user: User,
    params: DishSearchParams,
) -> DishSearchResponse:
    address = resolve_address(
        db, user, params
    )

    requires_eta = (
        params.max_eta_minutes is not None
        or params.sort_by == "eta_asc"
    )

    if requires_eta and address is None:
        raise SearchContextError(
            "A delivery address is required "
            "to calculate delivery time"
        )

    city = params.city or (
        address.city if address else None
    )

    if city is None:
        raise SearchContextError(
            "Specify a city or save a delivery address"
        )

    # Centralized deterministic safety policy.
    policy = build_safety_policy(
        user=user,
        requested_diet=params.diet,
        additional_allergens=params.exclude_allergens,
        requested_budget=params.max_price,
    )

    allowed_types = policy.allowed_types
    requires_jain = policy.requires_jain
    excluded_allergens = sorted(
        policy.excluded_allergens
    )
    price_limit = policy.max_total

    # Build the authoritative catalogue query.
    statement = (
        select(Dish, Restaurant)
        .join(
            Restaurant,
            Dish.restaurant_id == Restaurant.id,
        )
        .where(
            Restaurant.city == city,
            Restaurant.is_open.is_(True),
            Dish.veg_type.in_(allowed_types),
            Dish.spice_level >= params.min_spice,
        )
    )

    # Explicit nonveg searches must return nonveg dishes only.
    # This further narrows the existing safety policy.
    if (
        params.diet == "nonveg"
        and "nonveg" in allowed_types
    ):    
        statement = statement.where(
            Dish.veg_type == "nonveg"
        )

    if params.restaurant_id:
        get_restaurant(db, params.restaurant_id)

        statement = statement.where(
            Dish.restaurant_id == params.restaurant_id
        )

    if requires_jain:
        statement = statement.where(
            Dish.jain_friendly.is_(True)
        )

    if excluded_allergens:
        statement = statement.where(
            ~Dish.allergens.overlap(excluded_allergens)
        )

    if price_limit is not None:
        statement = statement.where(
            Dish.price <= price_limit
        )

    if params.query:
        statement = statement.where(
            Dish.name.icontains(
                params.query,
                autoescape=True,
            )
        )

    if params.cuisine:
        statement = statement.where(
            Restaurant.cuisine.icontains(
                params.cuisine,
                autoescape=True,
            )
        )

    rows = db.execute(statement).all()

    results = []

    # Calculate delivery estimates when an address exists.
    for dish, restaurant in rows:
        estimate = None

        if address is not None:
            estimate = estimate_delivery(
                restaurant.lat,
                restaurant.lng,
                address.lat,
                address.lng,
                dish.prep_minutes,
            )

        if (
            params.max_eta_minutes is not None
            and estimate is not None
            and estimate.eta_minutes > params.max_eta_minutes
        ):
            continue

        dish_data = DishResponse.model_validate(
            dish
        ).model_dump()

        results.append(
            DishSearchResult(
                **dish_data,
                restaurant_name=restaurant.name,
                city=restaurant.city,
                cuisine=restaurant.cuisine,
                distance_km=(
                    estimate.straight_line_km
                    if estimate else None
                ),
                travel_minutes=(
                    estimate.travel_minutes
                    if estimate else None
                ),
                eta_minutes=(
                    estimate.eta_minutes
                    if estimate else None
                ),
            )
        )

    # Apply deterministic sorting before pagination.
    if params.sort_by == "price_asc":
        results.sort(
            key=lambda item: (
                item.price,
                -item.rating,
                item.id,
            )
        )

    elif params.sort_by == "eta_asc":
        results.sort(
            key=lambda item: (
                item.eta_minutes
                if item.eta_minutes is not None
                else float("inf"),
                item.price,
                item.id,
            )
        )

    elif params.sort_by == "rating_desc":
        results.sort(
            key=lambda item: (
                -item.rating,
                item.id,
            )
        )

    else:
        results.sort(
            key=lambda item: (
                -item.rating,
                item.price,
                item.id,
            )
        )

    total = len(results)

    return DishSearchResponse(
        items=results[
            params.offset:
            params.offset + params.limit
        ],
        total=total,
        limit=params.limit,
        offset=params.offset,
        effective_allergens=excluded_allergens,
        effective_max_price=price_limit,
        eta_available=address is not None,
    )
