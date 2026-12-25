
from contextlib import asynccontextmanager
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langchain_core.messages import (
    AIMessage,
    HumanMessage,
)

from backend.app.agent import graph as agent_graph
from backend.app.agent.preference_memory import (
    apply_user_preferences,
)
from backend.app.schemas.conversation import (
    ConversationContext,
    RecentRecommendation,
)


@pytest.fixture
def fake_runtime(monkeypatch):
    def configure(tool_name, arguments):
        captured = {
            "calls": [],
            "prompts": [],
            "connections": 0,
        }

        class FakeLLM:
            def bind_tools(self, definitions):
                return self

            async def ainvoke(self, messages):
                captured["prompts"].append(
                    messages
                )

                if len(captured["prompts"]) == 1:
                    return AIMessage(
                        content="",
                        tool_calls=[
                            {
                                "name": tool_name,
                                "args": arguments,
                                "id": "call_1",
                                "type": "tool_call",
                            },
                        ],
                    )

                return AIMessage(
                    content="Discovery completed."
                )

        class FakeClient:
            async def discover_tools(self):
                return []

            async def call_tool(
                self,
                name,
                arguments,
            ):
                captured["calls"].append(
                    (name, arguments)
                )

                return SimpleNamespace(
                    isError=False,
                    structuredContent={
                        "success": True,
                        "matching_dishes": {
                            "items": [],
                        },
                    },
                )

        @asynccontextmanager
        async def fake_open_client(access_token):
            captured["connections"] += 1

            yield FakeClient()

        monkeypatch.setattr(
            agent_graph,
            "create_llm",
            lambda **kwargs: FakeLLM(),
        )

        monkeypatch.setattr(
            agent_graph,
            "get_settings",
            lambda: SimpleNamespace(
                agent_max_iterations=10,
            ),
        )

        monkeypatch.setattr(
            agent_graph,
            "open_twiggy_mcp_client",
            fake_open_client,
        )

        monkeypatch.setattr(
            agent_graph,
            "build_llm_tool_definitions",
            lambda *args, **kwargs: [],
        )

        return captured

    return configure


def make_context():
    return apply_user_preferences(
        ConversationContext(),
        "Find spicy vegetarian food in Chennai "
        "under Rs.300. No peanuts. "
        "Deliver within 30 minutes.",
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool_name",
    [
        "search_restaurants",
        "get_menu",
    ],
)
async def test_guarded_tool_execution(
    fake_runtime,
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

    captured = fake_runtime(
        tool_name,
        arguments,
    )

    result = await agent_graph.run_agent(
        "test-token",
        "Find spicy vegetarian food in Chennai "
        "under Rs.300. No peanuts. "
        "Deliver within 30 minutes.",
    )

    assert len(captured["calls"]) == 1

    name, effective = captured["calls"][0]

    assert name == tool_name
    assert effective["city"] == "Chennai"
    assert effective["diet"] == "veg"
    assert effective["exclude_allergens"] == ["peanut"]

    assert Decimal(
        effective["max_price"]
    ) == Decimal(300)

    assert effective["min_spice"] == 3
    assert effective["max_eta_minutes"] == 30

    assert result["tool_traces"][0][
        "arguments"
    ] == effective

    assert result["stop_reason"] == "completed"


@pytest.mark.asyncio
async def test_persisted_context_is_enforced(
    fake_runtime,
):
    captured = fake_runtime(
        "search_restaurants",
        {"query": "dosa"},
    )

    context = make_context()

    result = await agent_graph.run_agent(
        "test-token",
        "Show something cheaper",
        context=context,
    )

    _, arguments = captured["calls"][0]

    assert arguments["diet"] == "veg"
    assert arguments["exclude_allergens"] == ["peanut"]
    assert arguments["city"] == "Chennai"

    assert result["conversation_context"] == context


@pytest.mark.asyncio
async def test_history_fallback_recovers_preferences(
    fake_runtime,
):
    captured = fake_runtime(
        "search_restaurants",
        {},
    )

    await agent_graph.run_agent(
        "test-token",
        "More options",
        history=[
            HumanMessage(
                content=(
                    "Find vegetarian food in Chennai. "
                    "No peanuts."
                )
            ),
            AIMessage(
                content="Here are matching dishes."
            ),
        ],
    )

    _, arguments = captured["calls"][0]

    assert arguments["diet"] == "veg"
    assert arguments["city"] == "Chennai"
    assert arguments["exclude_allergens"] == ["peanut"]


@pytest.mark.asyncio
async def test_explicit_city_change(
    fake_runtime,
):
    captured = fake_runtime(
        "search_restaurants",
        {"city": "Chennai"},
    )

    context = make_context()

    result = await agent_graph.run_agent(
        "test-token",
        "Find food in Mumbai",
        context=context,
    )

    _, arguments = captured["calls"][0]

    assert arguments["city"] == "Mumbai"
    assert arguments["diet"] == "veg"

    assert (
        result["conversation_context"].city
        == "Mumbai"
    )

    assert context.city == "Chennai"


@pytest.mark.asyncio
async def test_invalid_model_arguments_not_executed(
    fake_runtime,
):
    captured = fake_runtime(
        "search_restaurants",
        {"max_price": -100},
    )

    result = await agent_graph.run_agent(
        "test-token",
        "Find some food",
    )

    assert captured["calls"] == []

    assert (
        result["tool_traces"][0]["success"]
        is False
    )


@pytest.mark.asyncio
async def test_disallowed_tool_not_executed(
    fake_runtime,
):
    captured = fake_runtime(
        "place_order",
        {},
    )

    result = await agent_graph.run_agent(
        "test-token",
        "Order food",
    )

    assert captured["calls"] == []

    assert (
        result["tool_traces"][0]["success"]
        is False
    )


@pytest.mark.asyncio
async def test_unsupported_allergy_requires_clarification(
    fake_runtime,
):
    captured = fake_runtime(
        "search_restaurants",
        {},
    )

    result = await agent_graph.run_agent(
        "test-token",
        "I am allergic to sesame",
    )

    assert captured["calls"] == []
    assert captured["prompts"] == []
    assert captured["connections"] == 0

    assert (
        result["stop_reason"]
        == "clarification_required"
    )


@pytest.mark.asyncio
async def test_prompt_receives_safe_context_only(
    fake_runtime,
):
    captured = fake_runtime(
        "search_restaurants",
        {},
    )

    context = make_context()

    confirmation_id = uuid4()

    context.pending_confirmation_id = (
        confirmation_id
    )

    context.recent_recommendations = [
        RecentRecommendation(
            dish_id="D0001",
            name="private-recommendation-marker",
            price=Decimal(100),
        ),
    ]

    await agent_graph.run_agent(
        "private-test-token",
        "More options",
        context=context,
    )

    system_prompt = captured[
        "prompts"
    ][0][0].content

    assert "Chennai" in system_prompt
    assert "peanut" in system_prompt

    assert (
        str(confirmation_id)
        not in system_prompt
    )

    assert (
        "private-recommendation-marker"
        not in system_prompt
    )

    assert (
        "private-test-token"
        not in system_prompt
    )


@pytest.mark.asyncio
async def test_ambiguous_city_requires_clarification(
    fake_runtime,
):
    captured = fake_runtime(
        "search_restaurants",
        {},
    )

    result = await agent_graph.run_agent(
        "test-token",
        "Find food in Mumbai and Chennai",
    )

    assert captured["calls"] == []
    assert captured["connections"] == 0

    assert (
        result["stop_reason"]
        == "clarification_required"
    )
