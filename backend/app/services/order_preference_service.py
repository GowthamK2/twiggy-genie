from collections import Counter
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.order import Order, OrderItem
from backend.app.models.restaurant import Restaurant

MAX_HISTORY_ORDERS = 50


@dataclass(frozen=True)
class OrderPreferences:
    """Soft preferences derived from previous orders."""

    dishes: dict[str, int] = field(default_factory=dict)
    restaurants: dict[str, int] = field(default_factory=dict)
    cuisines: dict[str, int] = field(default_factory=dict)

    @property
    def has_history(self) -> bool:
        return bool(
            self.dishes
            or self.restaurants
            or self.cuisines
        )

    def score(
        self,
        dish_id: str,
        restaurant_id: str,
        cuisine: str,
    ) -> tuple[int, int, int]:
        """Prefer familiar dishes, restaurants and cuisines."""

        return (
            self.dishes.get(dish_id, 0),
            self.restaurants.get(restaurant_id, 0),
            self.cuisines.get(cuisine.casefold(), 0),
        )


def load_order_preferences(
    db: Session,
    user_id: UUID,
) -> OrderPreferences:
    """Derive bounded, user-specific order preferences."""

    recent_orders = (
        select(Order.id)
        .where(
            Order.user_id == user_id,
            Order.status != "cancelled",
        )
        .order_by(
            Order.created_at.desc(),
            Order.id.desc(),
        )
        .limit(MAX_HISTORY_ORDERS)
    )

    statement = (
        select(
            OrderItem.order_id,
            OrderItem.dish_id,
            OrderItem.restaurant_id,
            Restaurant.cuisine,
        )
        .join(
            Restaurant,
            Restaurant.id == OrderItem.restaurant_id,
        )
        .where(
            OrderItem.order_id.in_(recent_orders)
        )
    )

    rows = db.execute(statement).all()

    dish_counts = Counter()
    restaurant_visits = set()
    cuisine_visits = set()

    for order_id, dish_id, restaurant_id, cuisine in rows:
        dish_counts[dish_id] += 1

        restaurant_visits.add(
            (order_id, restaurant_id)
        )

        if cuisine:
            cuisine_visits.add(
                (order_id, cuisine.casefold())
            )

    restaurant_counts = Counter(
        restaurant_id
        for _, restaurant_id in restaurant_visits
    )

    cuisine_counts = Counter(
        cuisine
        for _, cuisine in cuisine_visits
    )

    return OrderPreferences(
        dishes=dict(dish_counts),
        restaurants=dict(restaurant_counts),
        cuisines=dict(cuisine_counts),
    )