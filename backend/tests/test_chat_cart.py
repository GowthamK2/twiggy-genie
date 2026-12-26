import json
from decimal import Decimal

import pytest
from langchain_core.messages import ToolMessage

from backend.app.models import User
from backend.app.schemas.conversation import (
    ConversationContext,
    ConversationCreate,
    ConversationRestrictions,
    RecentRecommendation,
)
from backend.app.security.tokens import decode_access_token
from backend.app.services import chat_cart_service, chat_service
from backend.app.services.conversation_service import (
    create_conversation,
    get_owned_conversation,
)
from backend.tests import test_cart_api

# Reuse the existing isolated PostgreSQL fixtures.
db = test_cart_api.db
client = test_cart_api.client
headers = test_cart_api.headers
safe_dish = test_cart_api.safe_dish

CHAT = "/api/v1/chat"
CART = "/api/v1/cart"
CONVERSATIONS = "/api/v1/conversations"


@pytest.fixture(autouse=True)
def block_external_llm(monkeypatch):
    async def forbidden_agent(*args, **kwargs):
        pytest.fail(
            "Trusted cart commands must not invoke the LLM"
        )

    monkeypatch.setattr(
        chat_service,
        "run_agent",
        forbidden_agent,
    )


def seed_conversation(
    db,
    headers,
    dish,
    *,
    verified=True,
    budget=None,
    recommendation_price=None,
    max_eta_minutes=None,
):
    token = headers["Authorization"].removeprefix(
        "Bearer "
    )

    user = db.get(
        User,
        decode_access_token(token),
    )

    assert user is not None

    context = ConversationContext(
        city="Chennai",
        restrictions=ConversationRestrictions(
            diet="veg",
            exclude_allergens=["peanut"],
            max_total=budget,
        ),
        max_eta_minutes=max_eta_minutes,
        recent_recommendations=[
            RecentRecommendation(
                dish_id=dish.id,
                name=dish.name,
                price=(
                    dish.price
                    if recommendation_price is None
                    else recommendation_price
                ),
            ),
        ],
        recommendation_order_verified=verified,
    )

    created = create_conversation(
        db,
        user,
        ConversationCreate(),
        commit=False,
    )

    conversation = get_owned_conversation(
        db,
        user,
        created.id,
    )

    conversation.context = context.model_dump(
        mode="json"
    )

    db.commit()

    return created


def send_chat(
    client,
    headers,
    message,
    conversation_id=None,
    version=None,
):
    payload = {"message": message}

    if conversation_id is not None:
        payload["conversation_id"] = str(
            conversation_id
        )

    if version is not None:
        payload["expected_version"] = version

    return client.post(
        CHAT,
        headers=headers,
        json=payload,
    )


def read_cart(client, headers):
    response = client.get(
        CART,
        headers=headers,
    )

    assert response.status_code == 200

    return response.json()


def assert_empty_cart(client, headers):
    cart = read_cart(client, headers)

    assert cart["cart_id"] is None
    assert cart["item_count"] == 0
    assert cart["items"] == []


@pytest.mark.parametrize(
    "matching_display",
    [True, False],
)
def test_grounded_order_verification(
    client,
    headers,
    safe_dish,
    monkeypatch,
    matching_display,
):
    displayed_id = (
        safe_dish.id
        if matching_display
        else "D9999"
    )

    async def grounded_agent(*args, **kwargs):
        context = ConversationContext(
            city="Chennai",
            restrictions=ConversationRestrictions(
                diet="veg",
                exclude_allergens=["peanut"],
            ),
        )

        payload = {
            "success": True,
            "matching_dishes": {
                "items": [
                    {
                        "id": safe_dish.id,
                        "name": safe_dish.name,
                        "price": str(safe_dish.price),
                    },
                ],
            },
        }

        return {
            "messages": [
                ToolMessage(
                    content=json.dumps(payload),
                    name="search_restaurants",
                    tool_call_id="test-discovery",
                ),
            ],
            "final_response": (
                f"1. {safe_dish.name}\n"
                f"   - Dish ID: {displayed_id}"
            ),
            "conversation_context": context,
            "grounded_response_generated": True,
            "stop_reason": "completed",
            "iteration_count": 1,
            "tool_call_count": 1,
        }

    monkeypatch.setattr(
        chat_service,
        "run_agent",
        grounded_agent,
    )

    discovered = send_chat(
        client,
        headers,
        "Find vegetarian food in Chennai",
    )

    assert discovered.status_code == 200

    conversation = discovered.json()[
        "conversation"
    ]

    async def forbidden_agent(*args, **kwargs):
        pytest.fail("Cart selection invoked the LLM")

    monkeypatch.setattr(
        chat_service,
        "run_agent",
        forbidden_agent,
    )

    response = send_chat(
        client,
        headers,
        "Add the first one to my cart",
        conversation["id"],
        conversation["version"],
    )

    assert response.status_code == 200

    body = response.json()

    if matching_display:
        assert body["cart"]["item_count"] == 1

        assert body["cart"]["items"][0][
            "dish_id"
        ] == safe_dish.id

        assert body["execution"][
            "tool_call_count"
        ] == 0

    else:
        assert body["execution"][
            "stop_reason"
        ] == "clarification_required"

        assert_empty_cart(client, headers)


def test_cart_add_and_version_replay(
    db,
    client,
    headers,
    safe_dish,
):
    conversation = seed_conversation(
        db,
        headers,
        safe_dish,
    )

    first = send_chat(
        client,
        headers,
        "Add 2 of option 1",
        conversation.id,
        conversation.version,
    )

    assert first.status_code == 200, first.text

    body = first.json()

    assert body["cart"]["item_count"] == 2
    assert body["cart"]["items"][0]["quantity"] == 2

    assert body["conversation"]["version"] == (
        conversation.version + 1
    )

    assert body["execution"]["iteration_count"] == 0
    assert body["execution"]["tool_call_count"] == 0

    replay = send_chat(
        client,
        headers,
        "Add 2 of option 1",
        conversation.id,
        conversation.version,
    )

    assert replay.status_code == 409

    cart = read_cart(client, headers)

    assert cart["item_count"] == 2


def test_add_requires_expected_version(
    db,
    client,
    headers,
    safe_dish,
):
    conversation = seed_conversation(
        db,
        headers,
        safe_dish,
    )

    response = send_chat(
        client,
        headers,
        f"Add {safe_dish.id}",
        conversation.id,
    )

    assert response.status_code == 409

    assert_empty_cart(client, headers)


def test_exact_id_with_unverified_order(
    db,
    client,
    headers,
    safe_dish,
):
    conversation = seed_conversation(
        db,
        headers,
        safe_dish,
        verified=False,
    )

    response = send_chat(
        client,
        headers,
        f"Add {safe_dish.id}",
        conversation.id,
        conversation.version,
    )

    assert response.status_code == 200, response.text

    assert response.json()["cart"][
        "item_count"
    ] == 1


def test_cart_budget_rejection(
    db,
    client,
    headers,
    safe_dish,
):
    conversation = seed_conversation(
        db,
        headers,
        safe_dish,
        budget=safe_dish.price,
    )

    response = send_chat(
        client,
        headers,
        "Add 2 of option 1",
        conversation.id,
        conversation.version,
    )

    assert response.status_code == 409

    assert_empty_cart(client, headers)


def test_changed_price_rejected(
    db,
    client,
    headers,
    safe_dish,
):
    conversation = seed_conversation(
        db,
        headers,
        safe_dish,
        recommendation_price=(
            safe_dish.price + Decimal("1.00")
        ),
    )

    response = send_chat(
        client,
        headers,
        f"Add {safe_dish.id}",
        conversation.id,
        conversation.version,
    )

    assert response.status_code == 409

    assert_empty_cart(client, headers)


def test_eta_requires_delivery_address(
    db,
    client,
    headers,
    safe_dish,
):
    conversation = seed_conversation(
        db,
        headers,
        safe_dish,
        max_eta_minutes=30,
    )

    response = send_chat(
        client,
        headers,
        f"Add {safe_dish.id}",
        conversation.id,
        conversation.version,
    )

    assert response.status_code == 409

    assert_empty_cart(client, headers)


def test_failed_history_save_rolls_back_cart(
    db,
    client,
    headers,
    safe_dish,
    monkeypatch,
):
    conversation = seed_conversation(
        db,
        headers,
        safe_dish,
    )

    def failing_append(*args, **kwargs):
        raise RuntimeError(
            "Synthetic conversation persistence failure"
        )

    monkeypatch.setattr(
        chat_cart_service,
        "append_conversation_messages",
        failing_append,
    )

    with pytest.raises(
        RuntimeError,
        match="Synthetic conversation persistence failure",
    ):
        send_chat(
            client,
            headers,
            f"Add {safe_dish.id}",
            conversation.id,
            conversation.version,
        )

    assert_empty_cart(client, headers)

    history = client.get(
        f"{CONVERSATIONS}/{conversation.id}",
        headers=headers,
    )

    assert history.status_code == 200

    assert history.json()["conversation"][
        "version"
    ] == conversation.version


def test_view_cart_without_llm(
    client,
    headers,
):
    response = send_chat(
        client,
        headers,
        "Show my cart",
    )

    assert response.status_code == 200

    body = response.json()

    assert body["cart"]["item_count"] == 0
    assert body["cart"]["items"] == []

    assert body["execution"]["iteration_count"] == 0
    assert body["execution"]["tool_call_count"] == 0

    assert body["conversation"]["version"] == 2

def test_exact_dish_id_replay_rejected(
    db,
    client,
    headers,
    safe_dish,
):
    conversation = seed_conversation(
        db,
        headers,
        safe_dish,
    )

    message = f"Add {safe_dish.id}"

    first = send_chat(
        client,
        headers,
        message,
        conversation.id,
        conversation.version,
    )

    assert first.status_code == 200

    replay = send_chat(
        client,
        headers,
        message,
        conversation.id,
        conversation.version,
    )

    assert replay.status_code == 409

    cart = read_cart(client, headers)

    assert cart["item_count"] == 1