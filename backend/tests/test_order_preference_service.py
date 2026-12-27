from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.services.order_preference_service import (
    OrderPreferences,
    load_order_preferences,
)


def test_history_isolated_and_cancelled_excluded():
    engine = create_engine("sqlite+pysqlite:///:memory:")

    user_a = uuid4()
    user_b = uuid4()

    a1, a2, cancelled, b1 = [
        uuid4() for _ in range(4)
    ]

    with engine.begin() as conn:
        conn.exec_driver_sql(
            "CREATE TABLE orders ("
            "id TEXT, user_id TEXT, status TEXT, created_at TEXT)"
        )
        conn.exec_driver_sql(
            "CREATE TABLE order_items ("
            "order_id TEXT, dish_id TEXT, restaurant_id TEXT)"
        )
        conn.exec_driver_sql(
            "CREATE TABLE restaurants (id TEXT, cuisine TEXT)"
        )

        conn.exec_driver_sql(
            "INSERT INTO restaurants VALUES (?, ?)",
            [
                ("R001", "South Indian"),
                ("R002", "Chinese"),
            ],
        )

        conn.exec_driver_sql(
            "INSERT INTO orders VALUES (?, ?, ?, ?)",
            [
                (a1.hex, user_a.hex, "delivered", "2026-12-01"),
                (a2.hex, user_a.hex, "placed", "2026-12-02"),
                (
                    cancelled.hex, user_a.hex,
                    "cancelled", "2026-12-03",
                ),
                (b1.hex, user_b.hex, "delivered", "2026-12-04"),
            ],
        )

        conn.exec_driver_sql(
            "INSERT INTO order_items VALUES (?, ?, ?)",
            [
                (a1.hex, "D0001", "R001"),
                (a1.hex, "D0002", "R001"),
                (a2.hex, "D0001", "R001"),
                (cancelled.hex, "D0003", "R002"),
                (b1.hex, "D0004", "R002"),
            ],
        )

    with Session(engine) as db:
        first = load_order_preferences(db, user_a)
        second = load_order_preferences(db, user_b)
        empty = load_order_preferences(db, uuid4())

    engine.dispose()

    assert first.dishes == {"D0001": 2, "D0002": 1}
    assert first.restaurants == {"R001": 2}
    assert first.cuisines == {"south indian": 2}

    assert second.dishes == {"D0004": 1}
    assert second.restaurants == {"R002": 1}
    assert second.cuisines == {"chinese": 1}

    assert not empty.has_history


def test_preference_scores():
    preferences = OrderPreferences(
        dishes={"D0001": 4},
        restaurants={"R001": 3},
        cuisines={"south indian": 2},
    )

    assert preferences.score(
        "D0001", "R001", "South Indian"
    ) == (4, 3, 2)

    assert preferences.score(
        "D0099", "R999", "Chinese"
    ) == (0, 0, 0)
