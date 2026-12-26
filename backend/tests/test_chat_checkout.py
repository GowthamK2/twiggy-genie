from uuid import UUID

import pytest
from sqlalchemy import select

from backend.app.models import (
    Conversation,
    Order,
    OrderConfirmation,
)
from backend.app.security.tokens import decode_access_token
from backend.app.services import (
    chat_checkout_service,
    chat_service,
)
from backend.tests import (
    test_chat_cart,
    test_checkout_api,
)

# Reuse existing database and API fixtures.
db = test_checkout_api.db
client = test_checkout_api.client
headers = test_checkout_api.headers
safe_dish = test_checkout_api.safe_dish


@pytest.fixture(autouse=True)
def block_external_llm(monkeypatch):
    async def forbidden_agent(*args, **kwargs):
        pytest.fail(
            "Trusted checkout commands must not invoke the LLM"
        )

    monkeypatch.setattr(
        chat_service,
        "run_agent",
        forbidden_agent,
    )


def prepare_chat_checkout(
    db,
    client,
    headers,
    dish,
    *,
    with_address=True,
    with_cart=True,
    quantity=1,
    budget=None,
    max_eta_minutes=None,
):
    if with_address:
        test_checkout_api.create_address(
            client,
            headers,
        )

    if with_cart:
        test_checkout_api.add_item(
            client,
            headers,
            dish.id,
            quantity=quantity,
        )

    return test_chat_cart.seed_conversation(
        db,
        headers,
        dish,
        budget=budget,
        max_eta_minutes=max_eta_minutes,
    )


def list_confirmations(db, headers):
    token = headers["Authorization"].removeprefix(
        "Bearer "
    )

    user_id = decode_access_token(token)

    return db.scalars(
        select(OrderConfirmation)
        .where(
            OrderConfirmation.user_id == user_id
        )
        .execution_options(
            populate_existing=True,
        )
    ).all()


def assert_no_orders(db, headers):
    token = headers["Authorization"].removeprefix(
        "Bearer "
    )

    user_id = decode_access_token(token)

    orders = db.scalars(
        select(Order).where(
            Order.user_id == user_id
        )
    ).all()

    assert orders == []


def request_preview(
    client,
    headers,
    conversation,
):
    return test_chat_cart.send_chat(
        client,
        headers,
        "Preview my order",
        conversation.id,
        conversation.version,
    )


def test_chat_checkout_preview(
    db,
    client,
    headers,
    safe_dish,
):
    conversation = prepare_chat_checkout(
        db,
        client,
        headers,
        safe_dish,
    )

    response = request_preview(
        client,
        headers,
        conversation,
    )

    assert response.status_code == 200, response.text

    body = response.json()
    preview = body["checkout_preview"]

    assert preview["status"] == "pending"
    assert preview["approval_count"] == 0
    assert preview["required_approvals"] == 1

    assert preview["cart"]["item_count"] == 1
    assert preview["delivery_address"]["city"] == "Chennai"

    assert body["conversation"]["version"] == (
        conversation.version + 1
    )

    assert body["execution"]["iteration_count"] == 0
    assert body["execution"]["tool_call_count"] == 0
    assert body["checkout_confirmation"] is None

    stored = db.get(
        Conversation,
        conversation.id,
        populate_existing=True,
    )

    assert stored.context["pending_confirmation_id"] == (
        preview["confirmation_id"]
    )

    # The structured response contains the saved address,
    # but the public chat history need not contain it.
    assert (
        "Synthetic checkout test address"
        not in body["response"]
    )

    assert_no_orders(db, headers)


def test_stale_preview_replay_rejected(
    db,
    client,
    headers,
    safe_dish,
):
    conversation = prepare_chat_checkout(
        db,
        client,
        headers,
        safe_dish,
    )

    first = request_preview(
        client,
        headers,
        conversation,
    )

    assert first.status_code == 200

    replay = request_preview(
        client,
        headers,
        conversation,
    )

    assert replay.status_code == 409

    confirmations = list_confirmations(
        db,
        headers,
    )

    assert len(confirmations) == 1
    assert confirmations[0].status == "pending"


def test_preview_requires_expected_version(
    db,
    client,
    headers,
    safe_dish,
):
    conversation = prepare_chat_checkout(
        db,
        client,
        headers,
        safe_dish,
    )

    response = test_chat_cart.send_chat(
        client,
        headers,
        "Preview my order",
        conversation.id,
    )

    assert response.status_code == 409

    assert list_confirmations(db, headers) == []


def test_preview_requires_address(
    db,
    client,
    headers,
    safe_dish,
):
    conversation = prepare_chat_checkout(
        db,
        client,
        headers,
        safe_dish,
        with_address=False,
    )

    response = request_preview(
        client,
        headers,
        conversation,
    )

    assert response.status_code == 409

    assert list_confirmations(db, headers) == []

    assert_no_orders(db, headers)


def test_preview_requires_cart(
    db,
    client,
    headers,
    safe_dish,
):
    conversation = prepare_chat_checkout(
        db,
        client,
        headers,
        safe_dish,
        with_cart=False,
    )

    response = request_preview(
        client,
        headers,
        conversation,
    )

    assert response.status_code == 409

    assert list_confirmations(db, headers) == []


def test_preview_enforces_conversation_budget(
    db,
    client,
    headers,
    safe_dish,
):
    conversation = prepare_chat_checkout(
        db,
        client,
        headers,
        safe_dish,
        quantity=2,
        budget=safe_dish.price,
    )

    response = request_preview(
        client,
        headers,
        conversation,
    )

    assert response.status_code == 409

    assert list_confirmations(db, headers) == []

    # Rejecting checkout must preserve the existing cart.
    cart = test_chat_cart.read_cart(
        client,
        headers,
    )

    assert cart["item_count"] == 2


def test_preview_enforces_conversation_eta(
    db,
    client,
    headers,
    safe_dish,
):
    assert safe_dish.prep_minutes > 1

    conversation = prepare_chat_checkout(
        db,
        client,
        headers,
        safe_dish,
        max_eta_minutes=1,
    )

    response = request_preview(
        client,
        headers,
        conversation,
    )

    assert response.status_code == 409

    assert list_confirmations(db, headers) == []


@pytest.mark.parametrize(
    "message",
    [
        "Confirm my order",
        "Yes?",
        "I approve",
    ],
)
def test_chat_never_grants_approval(
    db,
    client,
    headers,
    safe_dish,
    message,
):
    conversation = prepare_chat_checkout(
        db,
        client,
        headers,
        safe_dish,
    )

    first = request_preview(
        client,
        headers,
        conversation,
    )

    assert first.status_code == 200

    current = first.json()["conversation"]

    response = test_chat_cart.send_chat(
        client,
        headers,
        message,
        current["id"],
        current["version"],
    )

    assert response.status_code == 200, response.text

    body = response.json()

    status = body["checkout_confirmation"]

    assert status["status"] == "pending"
    assert status["approval_count"] == 0
    assert status["ready_to_place"] is False

    assert body["execution"]["iteration_count"] == 0
    assert body["execution"]["tool_call_count"] == 0

    confirmations = list_confirmations(
        db,
        headers,
    )

    assert len(confirmations) == 1
    assert confirmations[0].approval_count == 0

    assert_no_orders(db, headers)


def test_new_chat_preview_revokes_previous(
    db,
    client,
    headers,
    safe_dish,
):
    conversation = prepare_chat_checkout(
        db,
        client,
        headers,
        safe_dish,
    )

    first = request_preview(
        client,
        headers,
        conversation,
    )

    assert first.status_code == 200

    first_body = first.json()

    old_id = first_body[
        "checkout_preview"
    ]["confirmation_id"]

    current = first_body["conversation"]

    second = test_chat_cart.send_chat(
        client,
        headers,
        "Preview my order",
        current["id"],
        current["version"],
    )

    assert second.status_code == 200

    new_id = second.json()[
        "checkout_preview"
    ]["confirmation_id"]

    assert new_id != old_id

    confirmations = {
        str(item.id): item
        for item in list_confirmations(
            db,
            headers,
        )
    }

    assert len(confirmations) == 2

    assert confirmations[old_id].status == "revoked"
    assert confirmations[new_id].status == "pending"

    stored = db.get(
        Conversation,
        conversation.id,
        populate_existing=True,
    )

    assert stored.context["pending_confirmation_id"] == new_id


def test_preview_history_failure_rolls_back(
    db,
    client,
    headers,
    safe_dish,
    monkeypatch,
):
    conversation = prepare_chat_checkout(
        db,
        client,
        headers,
        safe_dish,
    )

    # Create an existing valid confirmation through REST.
    original = client.post(
        "/api/v1/checkout/preview",
        headers=headers,
        json={},
    )

    assert original.status_code == 200

    original_id = UUID(
        original.json()["confirmation_id"]
    )

    def failing_append(*args, **kwargs):
        raise RuntimeError(
            "Synthetic checkout history persistence failure"
        )

    monkeypatch.setattr(
        chat_checkout_service,
        "append_conversation_messages",
        failing_append,
    )

    response = request_preview(
        client,
        headers,
        conversation,
    )

    assert response.status_code == 500

    confirmations = list_confirmations(
        db,
        headers,
    )

    # Both preview creation and previous confirmation
    # revocation must have been rolled back.
    assert len(confirmations) == 1

    assert confirmations[0].id == original_id
    assert confirmations[0].status == "pending"

    stored = db.get(
        Conversation,
        conversation.id,
        populate_existing=True,
    )

    assert stored.version == conversation.version

    assert stored.context[
        "pending_confirmation_id"
    ] is None

    assert_no_orders(db, headers)