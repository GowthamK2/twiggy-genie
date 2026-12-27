import pytest

from backend.app.agent.cart_intent import normalize_hinglish_cart_command
from backend.app.agent.discovery_response_guard import NO_MATCH_RESPONSE
from backend.app.agent.hinglish_response import localize_hinglish_discovery
from backend.app.agent.preference_memory import (
    PreferenceMemoryError,
    parse_explicit_preferences,
)


def test_hinglish_preferences():
    context = parse_explicit_preferences(
        "Mujhe Bengaluru mein teekha shakahari khana chahiye, "
        "300 rupaye ke andar, bina moongfali."
    )

    assert context.city == "Bengaluru"
    assert context.min_spice == 3
    assert context.restrictions.diet == "veg"
    assert "peanut" in context.restrictions.exclude_allergens
    assert float(context.restrictions.max_total) == 300


def test_unknown_hinglish_allergen_requires_clarification():
    with pytest.raises(PreferenceMemoryError):
        parse_explicit_preferences(
            "Mujhe mushroom se allergy hai"
        )


def test_hinglish_add_by_id():
    assert normalize_hinglish_cart_command(
        "D1058 cart mein daalo"
    ) == "add D1058 to my cart"


def test_hinglish_ordinal_add():
    assert normalize_hinglish_cart_command(
        "pehli option cart mein daalo"
    ) == "add first option to my cart"


def test_negative_cart_command_not_normalized():
    message = "D1058 cart mein mat daalo"

    assert normalize_hinglish_cart_command(message) == message


def test_hinglish_response_preserves_dish_id():
    response = localize_hinglish_discovery(
        "Here are matching dishes: Dish ID: D1058"
    )

    assert "Yeh matching dishes hain" in response
    assert "D1058" in response


def test_hinglish_no_match_preserves_restrictions():
    response = localize_hinglish_discovery(NO_MATCH_RESPONSE)

    assert "restrictions unchanged hain" in response
