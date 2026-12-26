import asyncio
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from backend.app.db.session import SessionLocal
from backend.app.main import app
from backend.app.models import (
    Cart,
    CartItem,
    Conversation,
    ConversationMessage,
    Dish,
    Restaurant,
    User,
)
from backend.app.schemas.conversation import (
    ChatRequest,
    ChatResponse,
    ConversationContext,
    ConversationCreate,
    ConversationRestrictions,
    RecentRecommendation,
)
from backend.app.services import chat_service
from backend.app.services.conversation_service import (
    ConversationConflictError,
    create_conversation,
)
from backend.tests.test_chat_concurrency import (
    verify_test_environment,
)


@pytest.mark.parametrize(
    "scenario",
    [
        "same-conversation",
        "different-conversations",
        "aggregate-budget",
    ],
)
def test_concurrent_cart_mutations(
    monkeypatch,
    scenario,
):
    verify_test_environment()

    email = (
        f"cart-concurrency-{uuid4().hex}@example.com"
    )

    barrier = Barrier(2)

    original_cart_turn = chat_service.process_cart_turn

    def synchronized_cart_turn(*args, **kwargs):
        # Both transactions must reach this point
        # before either acquires the user row lock.
        barrier.wait(timeout=10)

        return original_cart_turn(
            *args,
            **kwargs,
        )

    async def forbidden_agent(*args, **kwargs):
        pytest.fail(
            "Trusted cart mutations invoked an LLM"
        )

    monkeypatch.setattr(
        chat_service,
        "process_cart_turn",
        synchronized_cart_turn,
    )

    monkeypatch.setattr(
        chat_service,
        "run_agent",
        forbidden_agent,
    )

    try:
        with TestClient(app) as client:
            signup = client.post(
                "/api/v1/auth/signup",
                json={
                    "email": email,
                    "full_name": "Cart Concurrency Test",
                    "password": "TwiggyConcurrency@123",
                    "diet": "nonveg",
                    "allergens": [],
                    "default_budget": None,
                },
            )

            assert signup.status_code == 201

            token = signup.json()["access_token"]

        with SessionLocal() as db:
            user = db.scalar(
                select(User).where(
                    User.email == email
                )
            )

            assert user is not None

            user_id = user.id

            dish = db.scalars(
                select(Dish)
                .join(
                    Restaurant,
                    Dish.restaurant_id == Restaurant.id,
                )
                .where(
                    Restaurant.city == "Chennai",
                    Restaurant.is_open.is_(True),
                    Dish.veg_type == "veg",
                    Dish.price > 0,
                    Dish.price <= 300,
                    ~Dish.allergens.overlap(["peanut"]),
                )
                .order_by(Dish.id)
                .limit(1)
            ).first()

            assert dish is not None

            dish_id = dish.id

            context = ConversationContext(
                city="Chennai",
                restrictions=ConversationRestrictions(
                    diet="veg",
                    exclude_allergens=["peanut"],
                    max_total=(
                        dish.price
                        if scenario == "aggregate-budget"
                        else None
                    ),
                ),
                recent_recommendations=[
                    RecentRecommendation(
                        dish_id=dish.id,
                        name=dish.name,
                        price=dish.price,
                    ),
                ],
                recommendation_order_verified=True,
            )

            targets = []

            count = (
                1
                if scenario == "same-conversation"
                else 2
            )

            for _ in range(count):
                created = create_conversation(
                    db,
                    user,
                    ConversationCreate(),
                    commit=False,
                )

                conversation = db.get(
                    Conversation,
                    created.id,
                )

                assert conversation is not None

                conversation.context = (
                    context.model_dump(mode="json")
                )

                targets.append(
                    (created.id, created.version)
                )

            db.commit()

        if scenario == "same-conversation":
            targets.append(targets[0])

        quantities = (
            [1, 1]
            if scenario == "aggregate-budget"
            else [1, 2]
        )

        messages = [
            f"Add {dish_id}",
            f"Add {quantities[1]} {dish_id}",
        ]

        def worker(index):
            conversation_id, version = targets[index]

            request = ChatRequest(
                conversation_id=conversation_id,
                expected_version=version,
                message=messages[index],
            )

            # Each worker owns a separate connection
            # and SQLAlchemy session.
            with SessionLocal() as db:
                user = db.get(User, user_id)

                assert user is not None

                try:
                    return asyncio.run(
                        chat_service.process_chat(
                            db,
                            user,
                            token,
                            request,
                        )
                    )

                except ConversationConflictError as exc:
                    return exc

        with ThreadPoolExecutor(
            max_workers=2,
        ) as executor:
            futures = [
                executor.submit(worker, index)
                for index in range(2)
            ]

            results = [
                future.result(timeout=30)
                for future in futures
            ]

        successful = [
            index
            for index, result in enumerate(results)
            if isinstance(result, ChatResponse)
        ]

        rejected = [
            result
            for result in results
            if isinstance(
                result,
                ConversationConflictError,
            )
        ]

        expected_successes = (
            2
            if scenario == "different-conversations"
            else 1
        )

        assert len(successful) == expected_successes

        assert len(rejected) == (
            2 - expected_successes
        )

        if scenario == "same-conversation":
            assert "Conversation changed" in str(
                rejected[0]
            )

        if scenario == "aggregate-budget":
            assert "violates" in str(rejected[0])

        expected_quantity = sum(
            quantities[index]
            for index in successful
        )

        with SessionLocal() as db:
            active_carts = db.scalars(
                select(Cart).where(
                    Cart.user_id == user_id,
                    Cart.status == "active",
                )
            ).all()

            # Concurrent additions must not create
            # multiple active carts.
            assert len(active_carts) == 1

            cart = active_carts[0]

            items = db.scalars(
                select(CartItem).where(
                    CartItem.cart_id == cart.id
                )
            ).all()

            assert len(items) == 1
            assert items[0].dish_id == dish_id

            # Verify the actual committed quantity.
            assert items[0].quantity == expected_quantity

            for conversation_id, initial_version in set(
                targets
            ):
                conversation = db.get(
                    Conversation,
                    conversation_id,
                )

                assert conversation is not None

                winners = [
                    index
                    for index in successful
                    if targets[index][0] == conversation_id
                ]

                assert conversation.version == (
                    initial_version + len(winners)
                )

                records = db.scalars(
                    select(ConversationMessage)
                    .where(
                        ConversationMessage.conversation_id
                        == conversation_id
                    )
                    .order_by(
                        ConversationMessage.sequence
                    )
                ).all()

                assert len(records) == (
                    2 * len(winners)
                )

                if winners:
                    assert records[0].role == "human"
                    assert records[1].role == "ai"

                    assert records[0].payload[
                        "data"
                    ]["content"] == messages[
                        winners[0]
                    ]

    finally:
        # Clean up only the uniquely generated
        # synthetic test user's records.
        with SessionLocal() as db:
            owned_users = select(User.id).where(
                User.email == email
            )

            owned_carts = select(Cart.id).where(
                Cart.user_id.in_(owned_users)
            )

            db.execute(
                delete(CartItem).where(
                    CartItem.cart_id.in_(owned_carts)
                )
            )

            db.execute(
                delete(Cart).where(
                    Cart.user_id.in_(owned_users)
                )
            )

            db.execute(
                delete(User).where(
                    User.email == email
                )
            )

            db.commit()

            assert db.scalar(
                select(User.id).where(
                    User.email == email
                )
            ) is None