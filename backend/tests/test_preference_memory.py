
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from backend.app.agent.discovery_guard import (
    guard_discovery_arguments,
)
from backend.app.agent.preference_memory import (
    PreferenceMemoryError,
    apply_user_preferences,
    parse_explicit_preferences,
)
from backend.app.schemas.conversation import (
    ConversationContext,
    RecentRecommendation,
)


@pytest.fixture
def context():
    return apply_user_preferences(
        ConversationContext(),
        "Find spicy vegetarian food in Chennai "
        "under Rs.300. No peanuts. "
        "Deliver within 30 minutes.",
    )


def test_extract_complete_preferences(context):
    assert context.city == "Chennai"
    assert context.restrictions.diet == "veg"

    assert (
        context.restrictions.exclude_allergens
        == ["peanut"]
    )

    assert (
        context.restrictions.max_total
        == Decimal(300)
    )

    assert context.min_spice == 3
    assert context.max_eta_minutes == 30


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Vegetarian food", "veg"),
        ("Non-vegetarian food", "nonveg"),
        ("Jain food", "jain"),
        ("Eggetarian food", "egg"),
    ],
)
def test_diet_extraction(message, expected):
    result = parse_explicit_preferences(
        message
    )

    assert result.restrictions.diet == expected


def test_allergen_union_extraction():
    result = parse_explicit_preferences(
        "No peanuts, dairy and soy"
    )

    assert (
        result.restrictions.exclude_allergens
        == ["dairy", "peanut", "soy"]
    )


def test_allergen_aliases():
    result = parse_explicit_preferences(
        "Avoid groundnuts and prawns"
    )

    assert (
        result.restrictions.exclude_allergens
        == ["peanut", "shellfish"]
    )


def test_unknown_allergy_rejected():
    with pytest.raises(PreferenceMemoryError):
        parse_explicit_preferences(
            "I am allergic to sesame"
        )


def test_mixed_known_unknown_allergy_rejected():
    with pytest.raises(PreferenceMemoryError):
        parse_explicit_preferences(
            "I am allergic to peanuts and sesame"
        )


def test_valid_allergy_list():
    result = parse_explicit_preferences(
        "I am allergic to peanuts and dairy"
    )

    assert (
        result.restrictions.exclude_allergens
        == ["dairy", "peanut"]
    )


def test_eta_not_mistaken_for_budget():
    result = parse_explicit_preferences(
        "Deliver within 30 minutes"
    )

    assert result.restrictions.max_total is None
    assert result.max_eta_minutes == 30


def test_invalid_budget():
    with pytest.raises(PreferenceMemoryError):
        parse_explicit_preferences(
            "Food under Rs.0"
        )


def test_multiple_cities_rejected():
    with pytest.raises(PreferenceMemoryError):
        parse_explicit_preferences(
            "Find food in Chennai and Mumbai"
        )


def test_followup_preserves_preferences(context):
    result = apply_user_preferences(
        context,
        "Show some more options",
    )

    assert result == context


def test_budget_cannot_be_increased(context):
    result = apply_user_preferences(
        context,
        "Food under Rs.500",
    )

    assert (
        result.restrictions.max_total
        == Decimal(300)
    )


def test_budget_can_be_tightened(context):
    result = apply_user_preferences(
        context,
        "Food under Rs.200",
    )

    assert (
        result.restrictions.max_total
        == Decimal(200)
    )


def test_diet_cannot_be_weakened(context):
    result = apply_user_preferences(
        context,
        "Show nonveg food",
    )

    assert result.restrictions.diet == "veg"


def test_jain_is_more_restrictive(context):
    result = apply_user_preferences(
        context,
        "Only Jain food",
    )

    assert result.restrictions.diet == "jain"


def test_additional_allergen_persisted(context):
    result = apply_user_preferences(
        context,
        "Without dairy",
    )

    assert (
        result.restrictions.exclude_allergens
        == ["dairy", "peanut"]
    )


def test_city_can_be_explicitly_changed(context):
    result = apply_user_preferences(
        context,
        "Show restaurants in Mumbai",
    )

    assert result.city == "Mumbai"

    assert (
        result.restrictions
        == context.restrictions
    )


def test_spice_preference_preserved(context):
    result = apply_user_preferences(
        context,
        "Find dosa",
    )

    assert result.min_spice == 3


def test_eta_limit_cannot_be_weakened(context):
    result = apply_user_preferences(
        context,
        "Deliver within 45 minutes",
    )

    assert result.max_eta_minutes == 30


def test_changed_preferences_clear_stale_context(
    context,
):
    context.recent_recommendations = [
        RecentRecommendation(
            dish_id="D0001",
            name="Example dish",
            price=Decimal(100),
        ),
    ]

    context.pending_confirmation_id = uuid4()

    result = apply_user_preferences(
        context,
        "Without dairy",
    )

    assert result.recent_recommendations == []
    assert result.pending_confirmation_id is None


def test_unchanged_preferences_preserve_context(
    context,
):
    confirmation_id = uuid4()

    context.pending_confirmation_id = (
        confirmation_id
    )

    result = apply_user_preferences(
        context,
        "Show more options",
    )

    assert (
        result.pending_confirmation_id
        == confirmation_id
    )


def test_context_json_round_trip(context):
    restored = ConversationContext.model_validate_json(
        context.model_dump_json()
    )

    assert restored == context


@pytest.mark.parametrize(
    "tool_name",
    [
        "search_restaurants",
        "get_menu",
    ],
)
def test_guard_preserves_all_restrictions(
    context,
    tool_name,
):
    arguments = {
        "city": "Mumbai",
        "diet": "nonveg",
        "exclude_allergens": [],
        "max_price": 500,
        "min_spice": 0,
        "max_eta_minutes": 60,
    }

    if tool_name == "get_menu":
        arguments["restaurant_id"] = "R001"

    guarded = guard_discovery_arguments(
        tool_name,
        arguments,
        context,
    )

    assert guarded["city"] == "Chennai"
    assert guarded["diet"] == "veg"
    assert guarded["exclude_allergens"] == ["peanut"]

    assert Decimal(
        guarded["max_price"]
    ) == Decimal(300)

    assert guarded["min_spice"] == 3
    assert guarded["max_eta_minutes"] == 30


def test_guard_accepts_stricter_filters(context):
    result = guard_discovery_arguments(
        "search_restaurants",
        {
            "diet": "jain",
            "exclude_allergens": ["dairy"],
            "max_price": 200,
            "min_spice": 4,
            "max_eta_minutes": 20,
        },
        context,
    )

    assert result["diet"] == "jain"

    assert result["exclude_allergens"] == [
        "dairy",
        "peanut",
    ]

    assert Decimal(
        result["max_price"]
    ) == Decimal(200)

    assert result["min_spice"] == 4
    assert result["max_eta_minutes"] == 20


def test_guard_restores_omitted_filters(context):
    result = guard_discovery_arguments(
        "search_restaurants",
        {"query": "dosa"},
        context,
    )

    assert result["query"] == "dosa"
    assert result["city"] == "Chennai"
    assert result["diet"] == "veg"
    assert result["exclude_allergens"] == ["peanut"]


def test_guard_rejects_unknown_tool(context):
    with pytest.raises(PreferenceMemoryError):
        guard_discovery_arguments(
            "place_order",
            {},
            context,
        )


def test_guard_rejects_unknown_arguments(context):
    with pytest.raises(PreferenceMemoryError):
        guard_discovery_arguments(
            "search_restaurants",
            {"user_id": "another-user"},
            context,
        )


@pytest.mark.parametrize(
    "arguments",
    [
        {"diet": "invalid"},
        {"max_price": -100},
        {"min_spice": 6},
        {"exclude_allergens": ["unknown"]},
    ],
)
def test_guard_rejects_invalid_filters(
    context,
    arguments,
):
    with pytest.raises(ValidationError):
        guard_discovery_arguments(
            "search_restaurants",
            arguments,
            context,
        )


def test_guard_does_not_mutate_arguments(context):
    arguments = {
        "diet": "nonveg",
        "max_price": 500,
    }

    guard_discovery_arguments(
        "search_restaurants",
        arguments,
        context,
    )

    assert arguments == {
        "diet": "nonveg",
        "max_price": 500,
    }
