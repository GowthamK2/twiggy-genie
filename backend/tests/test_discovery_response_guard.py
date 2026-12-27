import json

from langchain_core.messages import HumanMessage, ToolMessage

from backend.app.agent.cart_intent import resolve_cart_intent
from backend.app.agent.discovery_response_guard import (
    guard_discovery_response,
)
from backend.app.schemas.conversation import ConversationContext


def test_unverified_cart_claim_blocked():
    response = guard_discovery_response(
        "Your selections have been added to the cart.",
        [],
    )

    assert "No cart or order change" in response


def test_allergen_relaxation_blocked():
    response = guard_discovery_response(
        "Would you like to relax the no-peanut restriction?",
        [],
    )

    assert "must be preserved" in response


def test_empty_search_preserves_restrictions():
    messages = [
        HumanMessage(content="Find spicy biryani without peanuts"),
        ToolMessage(
            name="search_restaurants",
            tool_call_id="test-search",
            content=json.dumps({
                "success": True,
                "matching_dishes": {
                    "items": [],
                    "total": 0,
                    "limit": 5,
                    "offset": 0,
                    "effective_allergens": ["peanut"],
                    "effective_max_price": None,
                    "eta_available": False,
                },
            }),
        ),
    ]

    response = guard_discovery_response(
        "Try removing your peanut restriction.",
        messages,
    )

    assert "No matching dishes" in response
    assert "have not been relaxed" in response


def test_voice_cart_request_requires_explicit_selection():
    result = resolve_cart_intent(
        "Yes, add to the cart.",
        ConversationContext(),
    )

    assert result.kind == "clarification_required"


def test_normal_response_unchanged():
    text = "What would you prefer: a snack or a meal?"

    assert guard_discovery_response(text, []) == text
