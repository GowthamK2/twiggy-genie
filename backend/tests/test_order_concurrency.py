
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from backend.app.core.config import get_settings
from backend.app.db.session import SessionLocal
from backend.app.main import app
from backend.app.models import (
    Address,
    Cart,
    CartItem,
    Dish,
    Order,
    OrderConfirmation,
    OrderItem,
    Restaurant,
    User,
)

PASSWORD = "ConcurrencyTest@123"
PREFIX = "/api/v1"


def verify_test_environment():
    settings = get_settings()

    assert settings.app_env in (
        "development",
        "testing",
    )

    assert settings.postgres_host in (
        "localhost",
        "127.0.0.1",
    )

    assert settings.postgres_db == "twiggy_genie"
    assert settings.postgres_port == 5433


def assert_status(response, expected):
    assert response.status_code == expected, (
        response.text
    )

    return response.json()


def find_safe_dish_id():
    with SessionLocal() as db:
        statement = (
            select(Dish.id)
            .join(
                Restaurant,
                Dish.restaurant_id == Restaurant.id,
            )
            .where(
                Restaurant.is_open.is_(True),
                Restaurant.city == "Chennai",
                Dish.veg_type == "veg",
                Dish.price > 0,
                Dish.price <= 300,
                ~Dish.allergens.overlap(["peanut"]),
            )
            .order_by(Dish.id)
            .limit(1)
        )

        dish_id = db.scalars(statement).first()

        assert dish_id is not None

        return dish_id


def cleanup_test_user(email):
    """Delete only records owned by this test user."""

    with SessionLocal() as db:
        user = db.scalars(
            select(User).where(
                User.email == email
            )
        ).one_or_none()

        if user is None:
            return

        user_id = user.id

        order_ids = select(Order.id).where(
            Order.user_id == user_id
        )

        cart_ids = select(Cart.id).where(
            Cart.user_id == user_id
        )

        db.execute(
            delete(OrderItem).where(
                OrderItem.order_id.in_(order_ids)
            )
        )

        db.execute(
            delete(Order).where(
                Order.user_id == user_id
            )
        )

        db.execute(
            delete(OrderConfirmation).where(
                OrderConfirmation.user_id == user_id
            )
        )

        db.execute(
            delete(CartItem).where(
                CartItem.cart_id.in_(cart_ids)
            )
        )

        db.execute(
            delete(Cart).where(
                Cart.user_id == user_id
            )
        )

        db.execute(
            delete(Address).where(
                Address.user_id == user_id
            )
        )

        db.execute(
            delete(User).where(
                User.id == user_id
            )
        )

        db.commit()


def prepare_approved_order(client, email):
    signup = assert_status(
        client.post(
            f"{PREFIX}/auth/signup",
            json={
                "email": email,
                "full_name": "Concurrency Test User",
                "password": PASSWORD,
                "diet": "veg",
                "allergens": ["peanut"],
                "default_budget": None,
            },
        ),
        201,
    )

    headers = {
        "Authorization": (
            f"Bearer {signup['access_token']}"
        )
    }

    assert_status(
        client.post(
            f"{PREFIX}/addresses",
            headers=headers,
            json={
                "label": "Test Home",
                "address_line": (
                    "Synthetic concurrency test address"
                ),
                "city": "Chennai",
                "postal_code": "600001",
                "lat": 13.0827,
                "lng": 80.2707,
                "is_default": True,
            },
        ),
        201,
    )

    dish_id = find_safe_dish_id()

    assert_status(
        client.post(
            f"{PREFIX}/cart/items",
            headers=headers,
            json={
                "dish_id": dish_id,
                "quantity": 1,
            },
        ),
        200,
    )

    preview = assert_status(
        client.post(
            f"{PREFIX}/checkout/preview",
            headers=headers,
            json={},
        ),
        200,
    )

    assert preview["required_approvals"] == 1

    confirmation_id = preview["confirmation_id"]

    approval = assert_status(
        client.post(
            f"{PREFIX}/checkout/confirm",
            headers=headers,
            json={
                "confirmation_id": confirmation_id,
                "approved": True,
                "approval_step": 1,
                "password": PASSWORD,
            },
        ),
        200,
    )

    assert approval["ready_to_place"] is True

    return headers, preview


def test_concurrent_order_placement():
    verify_test_environment()

    email = (
        f"concurrency-{uuid4().hex}@example.com"
    )

    barrier = Barrier(2)

    try:
        with TestClient(
            app,
            raise_server_exceptions=False,
        ) as client:
            headers, preview = (
                prepare_approved_order(
                    client,
                    email,
                )
            )

            confirmation_id = preview[
                "confirmation_id"
            ]

            def submit_order():
                # Both workers reach this point
                # before either submits its request.
                barrier.wait(timeout=10)

                response = client.post(
                    f"{PREFIX}/orders",
                    headers=headers,
                    json={
                        "confirmation_id": (
                            confirmation_id
                        ),
                    },
                )

                return (
                    response.status_code,
                    response.json(),
                )

            with ThreadPoolExecutor(
                max_workers=2,
            ) as executor:
                first = executor.submit(
                    submit_order
                )

                second = executor.submit(
                    submit_order
                )

                results = [
                    first.result(timeout=45),
                    second.result(timeout=45),
                ]

        status_codes = sorted(
            code for code, _ in results
        )

        assert status_codes == [201, 409], (
            results
        )

        successful_order = next(
            payload
            for code, payload in results
            if code == 201
        )

        with SessionLocal() as db:
            confirmation = db.get(
                OrderConfirmation,
                UUID(confirmation_id),
            )

            assert confirmation is not None
            assert confirmation.status == "consumed"
            assert confirmation.consumed_at is not None

            order_count = db.scalar(
                select(func.count())
                .select_from(Order)
                .where(
                    Order.confirmation_id
                    == UUID(confirmation_id)
                )
            )

            assert order_count == 1

            cart_order_count = db.scalar(
                select(func.count())
                .select_from(Order)
                .where(
                    Order.cart_id
                    == UUID(preview["cart_id"])
                )
            )

            assert cart_order_count == 1

            stored_order = db.get(
                Order,
                UUID(successful_order["id"]),
            )

            assert stored_order is not None

            item_count = db.scalar(
                select(func.count())
                .select_from(OrderItem)
                .where(
                    OrderItem.order_id
                    == stored_order.id
                )
            )

            assert item_count == 1

            cart = db.get(
                Cart,
                UUID(preview["cart_id"]),
            )

            assert cart is not None
            assert cart.status == "ordered"

            assert cart.version == (
                preview["cart_version"] + 1
            )

    finally:
        cleanup_test_user(email)
