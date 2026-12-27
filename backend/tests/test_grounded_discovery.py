from contextlib import asynccontextmanager
from copy import deepcopy

import pytest
from langchain_core.messages import AIMessage

from backend.app.agent import graph as agent_graph
from backend.app.agent.grounded_discovery import (
    complete_grounded_discovery,
    is_simple_discovery,
    plan_grounded_discovery,
    requests_more_options,
)
from backend.app.agent.recommendations import (
    extract_recent_recommendations,
)
from backend.app.schemas.conversation import (
    ConversationContext,
)


def make_dish(
    dish_id,
    name="Vegetarian Biryani",
    price="231.00",
):
    return {
        "id": dish_id,
        "restaurant_id": "R001",
        "restaurant_name": "Test Restaurant",
        "name": name,
        "city": "Chennai",
        "cuisine": "Indian",
        "veg_type": "veg",
        "jain_friendly": False,
        "spice_level": 3,
        "allergens": ["dairy"],
        "price": price,
        "prep_minutes": 15,
        "rating": 4.2,
        "distance_km": None,
        "travel_minutes": None,
        "eta_minutes": None,
    }


def make_payload(items, field="matching_dishes"):
    return {
        "success": True,
        field: {
            "items": items,
            "total": len(items),
            "limit": 10,
            "offset": 0,
            "effective_allergens": ["peanut"],
            "effective_max_price": "250.00",
            "eta_available": False,
        },
        "restaurants": {
            "items": [],
            "total": 0,
        },
        "error": None,
    }


@pytest.mark.parametrize(
    "message",
    [
        "Find spicy vegetarian food in Chennai",
        "Search for more options under Rs.250",
        "Show five dishes",
        "Recommend vegetarian meals",
    ],
)
def test_simple_discovery(message):
    assert is_simple_discovery(message)


@pytest.mark.parametrize(
    "message",
    [
        "Place my order",
        "Find food and add it to my cart",
        "Compare these dishes",
        "Show restaurant opening hours",
        "Why is this dish expensive?",
    ],
)
def test_complex_requests_use_normal_graph(message):
    assert not is_simple_discovery(message)


def test_default_discovery_limit():
    arguments = {
        "city": "Chennai",
        "diet": "veg",
        "max_price": "250",
    }

    plan = plan_grounded_discovery(
        "search_restaurants",
        arguments,
        "Find vegetarian food",
    )

    assert plan is not None
    assert plan.display_limit == 5
    assert plan.arguments["limit"] == 5
    assert plan.arguments["offset"] == 0

    assert plan.arguments["diet"] == "veg"
    assert plan.arguments["max_price"] == "250"

    assert "limit" not in arguments


def test_more_options_expand_candidate_page():
    plan = plan_grounded_discovery(
        "search_restaurants",
        {
            "limit": 5,
            "offset": 5,
            "diet": "veg",
            "max_price": "250",
        },
        "Search for more options under Rs.250",
        ["D0001", "D0002", "D0003"],
    )

    assert plan is not None
    assert plan.arguments["limit"] == 8
    assert plan.arguments["offset"] == 0
    assert plan.display_limit == 5

    assert plan.arguments["diet"] == "veg"
    assert plan.arguments["max_price"] == "250"

    assert plan.exclude_dish_ids == {
        "D0001",
        "D0002",
        "D0003",
    }


def test_more_request_detected():
    assert requests_more_options(
        "Show more options"
    )

    assert not requests_more_options(
        "Find spicy food"
    )


def test_large_discovery_uses_normal_graph():
    plan = plan_grounded_discovery(
        "search_restaurants",
        {"limit": 50},
        "Show vegetarian dishes",
    )

    assert plan is None


def test_grounded_response_preserves_budget():
    plan = plan_grounded_discovery(
        "search_restaurants",
        {"limit": 5},
        "Search for more dishes under Rs.500",
    )

    assert plan is not None

    result = complete_grounded_discovery(
        "search_restaurants",
        make_payload([make_dish("D0001")]),
        plan,
    )

    assert result is not None
    assert "₹250.00 per dish" in result.response
    assert "₹500" not in result.response
    assert "₹231.00" in result.response
    assert "Catalogue allergen exclusions: peanut" in (
        result.response
    )


def test_previously_shown_dishes_excluded():
    plan = plan_grounded_discovery(
        "search_restaurants",
        {"limit": 2},
        "Show more options",
        ["D0001"],
    )

    assert plan is not None

    payload = make_payload(
        [
            make_dish("D0001"),
            make_dish("D0002"),
            make_dish("D0002"),
            make_dish("D0003"),
            make_dish("D0004"),
        ]
    )

    original = deepcopy(payload)

    result = complete_grounded_discovery(
        "search_restaurants",
        payload,
        plan,
    )

    assert result is not None

    items = result.payload[
        "matching_dishes"
    ]["items"]

    assert [item["id"] for item in items] == [
        "D0002",
        "D0003",
    ]

    assert "restaurants" not in result.payload
    assert payload == original


def test_no_additional_dishes():
    plan = plan_grounded_discovery(
        "search_restaurants",
        {"limit": 5},
        "Show more options",
        ["D0001"],
    )

    assert plan is not None

    result = complete_grounded_discovery(
        "search_restaurants",
        make_payload([make_dish("D0001")]),
        plan,
    )

    assert result is not None

    assert result.payload[
        "matching_dishes"
    ]["items"] == []

    assert "No additional matching dishes" in (
        result.response
    )


def test_allergen_wording_and_unknown_eta():
    dish = make_dish("D0001")
    dish["allergens"] = []

    plan = plan_grounded_discovery(
        "search_restaurants",
        {},
        "Find vegetarian food",
    )

    assert plan is not None

    result = complete_grounded_discovery(
        "search_restaurants",
        make_payload([dish]),
        plan,
    )

    assert result is not None
    assert "Catalogue allergens: None listed" in (
        result.response
    )

    assert "cross-contamination" in result.response
    assert "Estimated delivery:" not in result.response


def test_verified_eta_displayed():
    dish = make_dish("D0001")
    dish["eta_minutes"] = 25

    payload = make_payload([dish])

    payload["matching_dishes"][
        "eta_available"
    ] = True

    plan = plan_grounded_discovery(
        "search_restaurants",
        {},
        "Find vegetarian food",
    )

    assert plan is not None

    result = complete_grounded_discovery(
        "search_restaurants",
        payload,
        plan,
    )

    assert result is not None

    assert "Estimated delivery: 25 minutes" in (
        result.response
    )


def test_menu_projection():
    plan = plan_grounded_discovery(
        "get_menu",
        {"restaurant_id": "R001"},
        "Show vegetarian dishes",
    )

    assert plan is not None

    result = complete_grounded_discovery(
        "get_menu",
        make_payload(
            [make_dish("D0001")],
            field="menu",
        ),
        plan,
    )

    assert result is not None
    assert result.payload["menu"]["items"]
    assert "restaurants" not in result.payload


@pytest.mark.parametrize(
    "payload",
    [
        {"success": False},
        {"success": True},
        {
            "success": True,
            "matching_dishes": {
                "items": ["invalid"],
            },
        },
    ],
)
def test_invalid_results_use_normal_graph(payload):
    plan = plan_grounded_discovery(
        "search_restaurants",
        {},
        "Find vegetarian food",
    )

    assert plan is not None

    assert complete_grounded_discovery(
        "search_restaurants",
        payload,
        plan,
    ) is None

class FakeDiscoveryModel:
    def __init__(self, arguments):
        self.arguments = arguments
        self.calls = 0

    def bind_tools(self, definitions):
        return self

    async def ainvoke(self, messages):
        self.calls += 1

        if self.calls == 1:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "search_restaurants",
                        "args": self.arguments,
                        "id": "discovery-call-1",
                        "type": "tool_call",
                    },
                ],
            )

        return AIMessage(
            content="Normal LLM response",
        )


class FakeDiscoveryClient:
    async def discover_tools(self):
        return []


def install_fake_discovery(
    monkeypatch,
    payload,
    arguments=None,
):
    model = FakeDiscoveryModel(
        arguments
        if arguments is not None
        else {"limit": 2}
    )

    executed = []

    @asynccontextmanager
    async def fake_open_client(access_token):
        yield FakeDiscoveryClient()

    async def fake_execute(
        client,
        name,
        arguments,
    ):
        executed.append(
            (name, deepcopy(arguments))
        )

        return deepcopy(payload)

    monkeypatch.setattr(
        agent_graph,
        "open_twiggy_mcp_client",
        fake_open_client,
    )

    monkeypatch.setattr(
        agent_graph,
        "create_llm",
        lambda **kwargs: model,
    )

    monkeypatch.setattr(
        agent_graph,
        "build_llm_tool_definitions",
        lambda *args, **kwargs: [],
    )

    monkeypatch.setattr(
        agent_graph,
        "execute_discovery_tool",
        fake_execute,
    )

    return model, executed


@pytest.mark.asyncio
async def test_grounded_graph_uses_one_inference(
    monkeypatch,
):
    model, executed = install_fake_discovery(
        monkeypatch,
        make_payload(
            [
                make_dish("D0001"),
                make_dish("D0002"),
            ]
        ),
        {
            "diet": "nonveg",
            "max_price": 500,
            "limit": 2,
        },
    )

    result = await agent_graph.run_agent(
        "synthetic-test-token",
        (
            "Find spicy vegetarian food in Chennai "
            "under Rs.300. No peanuts."
        ),
    )

    assert model.calls == 1
    assert len(executed) == 1

    arguments = executed[0][1]

    assert arguments["city"] == "Chennai"
    assert arguments["diet"] == "veg"
    assert arguments["exclude_allergens"] == ["peanut"]
    assert arguments["min_spice"] == 3

    assert result["iteration_count"] == 1
    assert result["tool_call_count"] == 1
    assert result["stop_reason"] == "completed"

    assert "₹250.00 per dish" in result[
        "final_response"
    ]

    recommendations = extract_recent_recommendations(
        result["messages"]
    )

    assert recommendations is not None
    assert len(recommendations) == 2


@pytest.mark.asyncio
async def test_grounded_followup_preserves_previous_ids(
    monkeypatch,
):
    context = ConversationContext.model_validate(
        {
            "city": "Chennai",
            "min_spice": 3,
            "restrictions": {
                "diet": "veg",
                "exclude_allergens": ["peanut"],
                "max_total": "300",
            },
            "recent_recommendations": [
                {
                    "dish_id": "D0001",
                    "name": "Previously Shown Dish",
                    "price": "231.00",
                },
            ],
        }
    )

    model, executed = install_fake_discovery(
        monkeypatch,
        make_payload(
            [
                make_dish(
                    "D0001",
                    "Previously Shown Dish",
                ),
                make_dish("D0002", "Fresh Dish One"),
                make_dish("D0003", "Fresh Dish Two"),
            ]
        ),
        {
            "limit": 2,
            "offset": 5,
        },
    )

    result = await agent_graph.run_agent(
        "synthetic-test-token",
        "Search for more options under Rs.250",
        context=context,
    )

    assert model.calls == 1
    assert len(executed) == 1

    arguments = executed[0][1]

    assert arguments["limit"] == 3
    assert arguments["offset"] == 0
    assert arguments["diet"] == "veg"
    assert arguments["exclude_allergens"] == ["peanut"]

    assert float(arguments["max_price"]) == 250

    recommendations = extract_recent_recommendations(
        result["messages"]
    )

    assert recommendations is not None

    assert [
        item.dish_id
        for item in recommendations
    ] == ["D0002", "D0003"]

    assert "Previously Shown Dish" not in (
        result["final_response"]
    )

    assert "Fresh Dish One" in result[
        "final_response"
    ]


@pytest.mark.asyncio
async def test_complex_request_keeps_llm_path(
    monkeypatch,
):
    model, executed = install_fake_discovery(
        monkeypatch,
        make_payload(
            [make_dish("D0001")]
        ),
    )

    result = await agent_graph.run_agent(
        "synthetic-test-token",
        "Compare these vegetarian dishes",
    )

    assert model.calls == 2
    assert len(executed) == 1

    assert result["final_response"] == (
        "Normal LLM response"
    )


@pytest.mark.asyncio
async def test_invalid_grounded_result_keeps_llm_path(
    monkeypatch,
):
    model, executed = install_fake_discovery(
        monkeypatch,
        {
            "success": True,
            "matching_dishes": {
                "items": [],
            },
        },
    )

    result = await agent_graph.run_agent(
        "synthetic-test-token",
        "Find vegetarian food",
    )

    assert model.calls == 2
    assert len(executed) == 1

    assert result["final_response"] == (
        "Normal LLM response"
    )


@pytest.mark.asyncio
async def test_failed_tool_keeps_llm_path(
    monkeypatch,
):
    model, executed = install_fake_discovery(
        monkeypatch,
        {
            "success": False,
            "error": {
                "code": "CATALOGUE_UNAVAILABLE",
                "message": "Catalogue unavailable",
            },
        },
    )

    result = await agent_graph.run_agent(
        "synthetic-test-token",
        "Find vegetarian food",
    )

    assert model.calls == 2
    assert len(executed) == 1

    assert result["tool_traces"][0]["success"] is False

def test_redundant_spice_query_removed():
    arguments = {
        "query": "spicy",
        "diet": "veg",
        "min_spice": 3,
        "max_price": "300",
        "exclude_allergens": ["peanut"],
    }

    plan = plan_grounded_discovery(
        "search_restaurants",
        arguments,
        "Find spicy vegetarian food in Chennai",
    )

    assert plan is not None
    assert "query" not in plan.arguments
    assert plan.arguments["min_spice"] == 3
    assert plan.arguments["diet"] == "veg"
    assert plan.arguments["max_price"] == "300"
    assert plan.arguments["exclude_allergens"] == [
        "peanut",
    ]

    assert arguments["query"] == "spicy"


@pytest.mark.parametrize(
    ("query", "message", "spice"),
    [
        (
            "spicy paneer",
            "Find spicy paneer dishes",
            3,
        ),
        (
            "spicy",
            "Find dish named spicy",
            3,
        ),
        (
            "spicy",
            "Find spicy vegetarian food",
            0,
        ),
    ],
)
def test_meaningful_query_preserved(
    query,
    message,
    spice,
):
    plan = plan_grounded_discovery(
        "search_restaurants",
        {
            "query": query,
            "min_spice": spice,
        },
        message,
    )

    assert plan is not None
    assert plan.arguments["query"] == query


def test_empty_catalogue_uses_normal_graph():
    plan = plan_grounded_discovery(
        "search_restaurants",
        {},
        "Find vegetarian food",
    )

    assert plan is not None

    result = complete_grounded_discovery(
        "search_restaurants",
        make_payload([]),
        plan,
    )

    assert result is None


@pytest.mark.asyncio
async def test_empty_search_allows_llm_recovery(
    monkeypatch,
):
    model, executed = install_fake_discovery(
        monkeypatch,
        make_payload([]),
    )

    result = await agent_graph.run_agent(
        "synthetic-test-token",
        "Find vegetarian food",
    )

    assert len(executed) == 1
    assert model.calls == 2

    assert "No matching dishes" in result["final_response"]
    assert "have not been relaxed" in result["final_response"]


def test_personalized_ranking():
    from backend.app.services.order_preference_service import (
        OrderPreferences,
    )

    preferences = OrderPreferences(
        dishes={"D0002": 4, "D0099": 10},
    )

    plan = plan_grounded_discovery(
        "search_restaurants",
        {
            "diet": "veg",
            "max_price": "250",
            "exclude_allergens": ["peanut"],
            "limit": 2,
        },
        "Recommend vegetarian food based on my previous orders",
        order_preferences=preferences,
    )

    assert plan is not None
    assert plan.arguments["diet"] == "veg"
    assert plan.arguments["max_price"] == "250"
    assert plan.arguments["exclude_allergens"] == ["peanut"]
    assert plan.arguments["limit"] == 30

    payload = make_payload([
        make_dish("D0001"),
        make_dish("D0002"),
        make_dish("D0003"),
    ])

    result = complete_grounded_discovery(
        "search_restaurants", payload, plan
    )

    assert result is not None
    items = result.payload["matching_dishes"]["items"]

    assert [item["id"] for item in items] == [
        "D0002", "D0001"
    ]
    assert "Personalized using your previous orders" in (
        result.response
    )


def test_new_user_discovery_has_no_personalization():
    from backend.app.services.order_preference_service import (
        OrderPreferences,
    )

    plan = plan_grounded_discovery(
        "search_restaurants",
        {"limit": 2},
        "Recommend vegetarian food",
        order_preferences=OrderPreferences(),
    )

    assert plan is not None
    assert plan.arguments["limit"] == 2
    assert plan.order_preferences is None


def test_more_options_preserve_freshness_with_history():
    from backend.app.services.order_preference_service import (
        OrderPreferences,
    )

    plan = plan_grounded_discovery(
        "search_restaurants",
        {"limit": 2},
        "Show more options",
        ["D0001"],
        order_preferences=OrderPreferences(
            dishes={"D0001": 10}
        ),
    )

    assert plan is not None
    assert plan.order_preferences is None

    result = complete_grounded_discovery(
        "search_restaurants",
        make_payload([
            make_dish("D0001"),
            make_dish("D0002"),
            make_dish("D0003"),
        ]),
        plan,
    )

    assert result is not None
    assert [
        item["id"]
        for item in result.payload["matching_dishes"]["items"]
    ] == ["D0002", "D0003"]


@pytest.mark.asyncio
async def test_personalized_graph_preserves_safety(
    monkeypatch,
):
    from backend.app.services.order_preference_service import (
        OrderPreferences,
    )

    _, executed = install_fake_discovery(
        monkeypatch,
        make_payload([
            make_dish("D0001"),
            make_dish("D0002"),
        ]),
        {
            "diet": "nonveg",
            "max_price": 500,
            "limit": 2,
        },
    )

    result = await agent_graph.run_agent(
        "synthetic-test-token",
        "Recommend vegetarian food under Rs.250. No peanuts.",
        order_preferences=OrderPreferences(
            dishes={"D0002": 5}
        ),
    )

    assert len(executed) == 1
    arguments = executed[0][1]

    assert arguments["diet"] == "veg"
    assert float(arguments["max_price"]) == 250
    assert arguments["exclude_allergens"] == ["peanut"]

    recommendations = extract_recent_recommendations(
        result["messages"]
    )

    assert recommendations is not None
    assert [
        item.dish_id for item in recommendations
    ] == ["D0002", "D0001"]



@pytest.mark.asyncio
async def test_hinglish_grounded_graph(monkeypatch):
    _, executed = install_fake_discovery(
        monkeypatch,
        make_payload([
            make_dish("D0001"),
            make_dish("D0002"),
        ]),
        {
            "diet": "nonveg",
            "max_price": 500,
            "limit": 2,
        },
    )

    result = await agent_graph.run_agent(
        "synthetic-test-token",
        "Mujhe Bengaluru mein teekha shakahari khana chahiye, "
        "300 rupaye ke andar, bina moongfali.",
    )

    assert len(executed) == 1

    arguments = executed[0][1]

    assert arguments["diet"] == "veg"
    assert float(arguments["max_price"]) == 300
    assert arguments["exclude_allergens"] == ["peanut"]

    assert result["grounded_response_generated"] is True
    assert "Yeh matching dishes hain" in result["final_response"]
    assert "Dish ID: D0001" in result["final_response"]

    recommendations = extract_recent_recommendations(
        result["messages"]
    )

    assert recommendations is not None
    assert [
        item.dish_id for item in recommendations
    ] == ["D0001", "D0002"]



@pytest.mark.asyncio
async def test_contextual_grounded_graph(monkeypatch):
    from backend.app.agent.preference_memory import (
        parse_explicit_preferences,
    )
    from backend.app.services.meal_context_service import (
        MealContext,
        WeatherSnapshot,
    )

    payload = make_payload([
        make_dish("D0001"),
        make_dish("D0002"),
    ])

    items = payload["matching_dishes"]["items"]

    items[0]["name"] = "Masala Dosa"
    items[1]["name"] = "Samosa"

    model, executed = install_fake_discovery(
        monkeypatch,
        payload,
    )

    async def fake_context(city, *, weather_requested):
        assert city == "Bengaluru"
        assert weather_requested is True

        return MealContext(
            city=city,
            period="evening snack",
            local_time="16:00",
            weather_requested=True,
            weather=WeatherSnapshot(
                20.0, "rainy or stormy"
            ),
        )

    monkeypatch.setattr(
        agent_graph,
        "load_meal_context",
        fake_context,
    )

    context = parse_explicit_preferences(
        "Find vegetarian food under Rs.250. No peanuts."
    )

    result = await agent_graph.run_agent(
        "synthetic-test-token",
        "Recommend food based on current time and weather",
        context=context,
        default_city="Bengaluru",
    )

    assert len(executed) == 1
    assert model.calls == 0

    arguments = executed[0][1]

    assert arguments["diet"] == "veg"
    assert float(arguments["max_price"]) == 250
    assert arguments["exclude_allergens"] == ["peanut"]

    assert result["grounded_response_generated"] is True
    assert "Open-Meteo" in result["final_response"]

    recommendations = extract_recent_recommendations(
        result["messages"]
    )

    assert recommendations is not None
    assert [
        item.dish_id for item in recommendations
    ] == ["D0002", "D0001"]
