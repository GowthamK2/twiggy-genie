import pytest

from backend.tests import test_checkout_api as checkout_fixtures
from backend.tests.test_checkout_api import (
    add_item,
    create_address,
)

client = checkout_fixtures.client
db = checkout_fixtures.db
headers = checkout_fixtures.headers
safe_dish = checkout_fixtures.safe_dish


CHAT = "/api/v1/chat"
CONVERSATIONS = "/api/v1/conversations"
ORDERS = "/api/v1/orders"


def send_chat(client, headers, conversation, message):
    return client.post(
        CHAT,
        headers=headers,
        json={
            "conversation_id": conversation["id"],
            "expected_version": conversation["version"],
            "message": message,
        },
    )


def prepare_checkout(client, headers, dish, quantity):
    create_address(client, headers)

    add_item(
        client,
        headers,
        dish.id,
        quantity=quantity,
    )

    created = client.post(
        CONVERSATIONS,
        headers=headers,
        json={"title": "Checkout verification"},
    )

    assert created.status_code in (200, 201), created.text

    response = send_chat(
        client,
        headers,
        created.json(),
        "Place my order",
    )

    assert response.status_code == 200, response.text

    result = response.json()

    assert result["order"] is None
    assert result["checkout_preview"] is not None

    return result


def order_count(client, headers):
    response = client.get(
        ORDERS,
        headers=headers,
    )

    assert response.status_code == 200

    return response.json()["total"]


@pytest.mark.parametrize(
    ("quantity", "required_approvals"),
    [
        (1, 1),
        (21, 2),
    ],
)
def test_explicit_chat_ordering(
    client,
    headers,
    safe_dish,
    quantity,
    required_approvals,
):
    preview = prepare_checkout(
        client,
        headers,
        safe_dish,
        quantity,
    )

    assert (
        preview["checkout_preview"]["required_approvals"]
        == required_approvals
    )

    assert order_count(client, headers) == 0

    conversation = preview["conversation"]

    first = send_chat(
        client,
        headers,
        conversation,
        "Yes",
    )

    assert first.status_code == 200, first.text

    result = first.json()

    replay = send_chat(
        client,
        headers,
        conversation,
        "Yes",
    )

    assert replay.status_code == 409

    if required_approvals == 2:
        assert result["order"] is None

        assert (
            result["checkout_confirmation"]["approval_count"]
            == 1
        )

        assert order_count(client, headers) == 0

        second = send_chat(
            client,
            headers,
            result["conversation"],
            "Yes",
        )

        assert second.status_code == 200, second.text

        result = second.json()

    assert result["order"] is not None
    assert result["order"]["status"] == "placed"

    assert result["checkout_confirmation"]["status"] == "consumed"

    assert result["cart"]["item_count"] == 0

    assert order_count(client, headers) == 1


def test_stale_chat_confirmation(
    client,
    headers,
    safe_dish,
):
    preview = prepare_checkout(
        client,
        headers,
        safe_dish,
        1,
    )

    question = send_chat(
        client,
        headers,
        preview["conversation"],
        "Yes?",
    )

    assert question.status_code == 200

    assert question.json()["order"] is None

    confirmation = send_chat(
        client,
        headers,
        question.json()["conversation"],
        "Yes",
    )

    assert confirmation.status_code == 409

    assert order_count(client, headers) == 0

def test_chat_quantity_edit(
    client,
    headers,
    safe_dish,
):
    preview = prepare_checkout(
        client,
        headers,
        safe_dish,
        1,
    )

    response = send_chat(
        client,
        headers,
        preview["conversation"],
        "Make it two",
    )

    assert response.status_code == 200, response.text

    result = response.json()

    assert result["cart"]["item_count"] == 2

    assert result["cart"]["items"][0]["quantity"] == 2

    assert result["order"] is None

    assert order_count(client, headers) == 0


def test_chat_less_spicy_swap(
    db,
    client,
    headers,
):
    from backend.app.models import Dish, Restaurant

    spicy_dish = checkout_fixtures.find_dish(
        db,
        Restaurant.is_open.is_(True),
        Restaurant.city == "Chennai",
        Dish.veg_type == "veg",
        Dish.spice_level >= 3,
        Dish.price <= 300,
        ~Dish.allergens.overlap(["peanut"]),
    )

    preview = prepare_checkout(
        client,
        headers,
        spicy_dish,
        1,
    )

    response = send_chat(
        client,
        headers,
        preview["conversation"],
        f"Swap {spicy_dish.id} for something less spicy",
    )

    assert response.status_code == 200, response.text

    result = response.json()

    assert result["cart"]["item_count"] == 1

    replacement_id = result["cart"]["items"][0]["dish_id"]

    assert replacement_id != spicy_dish.id

    replacement = db.get(Dish, replacement_id)

    assert replacement.spice_level < spicy_dish.spice_level

    assert replacement.veg_type == "veg"

    assert "peanut" not in replacement.allergens

    assert result["order"] is None

    assert order_count(client, headers) == 0