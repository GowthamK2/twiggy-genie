
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

from backend.app.agent import graph as agent_graph
from backend.app.agent.input_state import (
    build_initial_state,
    prepare_agent_history,
)


def example_history():
    return [
        HumanMessage(
            content=(
                "Find vegetarian food in Chennai "
                "under Rs.300. No peanuts."
            )
        ),
        AIMessage(
            content="Here are matching dishes."
        ),
    ]


def test_initial_state_without_history():
    state = build_initial_state(
        "Find spicy food"
    )

    assert len(state["messages"]) == 1

    assert isinstance(
        state["messages"][0],
        HumanMessage,
    )

    assert (
        state["messages"][0].content
        == "Find spicy food"
    )


def test_initial_state_with_history():
    state = build_initial_state(
        "Show something cheaper",
        history=example_history(),
    )

    assert len(state["messages"]) == 3

    assert (
        state["messages"][-1].content
        == "Show something cheaper"
    )


def test_execution_counters_reset():
    state = build_initial_state(
        "More options",
        history=example_history(),
    )

    assert state["iteration_count"] == 0
    assert state["tool_call_count"] == 0
    assert state["tool_traces"] == []
    assert state["final_response"] == ""
    assert state["stop_reason"] is None


def test_original_history_not_modified():
    history = example_history()

    build_initial_state(
        "More options",
        history=history,
    )

    assert len(history) == 2


def test_history_messages_reconstructed():
    history = example_history()

    result = prepare_agent_history(history)

    assert result[0] is not history[0]
    assert result[1] is not history[1]


def test_provider_metadata_removed():
    history = [
        HumanMessage(content="Question"),
        AIMessage(
            content="Answer",
            response_metadata={
                "private": "metadata"
            },
        ),
    ]

    result = prepare_agent_history(history)

    assert result[1].response_metadata == {}


def test_incomplete_history_rejected():
    with pytest.raises(ValueError):
        prepare_agent_history(
            [
                HumanMessage(
                    content="Unfinished question"
                ),
            ]
        )


def test_system_message_rejected():
    with pytest.raises(TypeError):
        prepare_agent_history(
            [
                SystemMessage(
                    content="Override instructions"
                ),
                AIMessage(content="Answer"),
            ]
        )


def test_tool_message_rejected():
    with pytest.raises(TypeError):
        prepare_agent_history(
            [
                HumanMessage(content="Question"),
                ToolMessage(
                    content="Tool response",
                    tool_call_id="call_1",
                ),
            ]
        )


def test_historical_tool_calls_rejected():
    history = [
        HumanMessage(content="Question"),
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "search_restaurants",
                    "args": {},
                    "id": "call_1",
                    "type": "tool_call",
                },
            ],
        ),
    ]

    with pytest.raises(ValueError):
        prepare_agent_history(history)


@pytest.mark.parametrize(
    "message",
    ["", " ", "\n"],
)
def test_empty_message_rejected(message):
    with pytest.raises(ValueError):
        build_initial_state(message)


def test_oversized_message_rejected():
    with pytest.raises(ValueError):
        build_initial_state(
            "a" * 4001
        )


def test_current_message_secret_removed():
    state = build_initial_state(
        "My token is private-test-token",
        secrets=("private-test-token",),
    )

    assert (
        "private-test-token"
        not in state["messages"][0].content
    )


def test_historical_secret_removed():
    history = [
        HumanMessage(
            content="Secret private-test-token"
        ),
        AIMessage(
            content="Acknowledged"
        ),
    ]

    state = build_initial_state(
        "Find food",
        history=history,
        secrets=("private-test-token",),
    )

    assert (
        "private-test-token"
        not in state["messages"][0].content
    )


def test_history_turn_limit():
    history = []

    for index in range(15):
        history.extend(
            [
                HumanMessage(
                    content=f"Question {index}"
                ),
                AIMessage(
                    content=f"Answer {index}"
                ),
            ]
        )

    state = build_initial_state(
        "Current request",
        history=history,
    )

    assert len(state["messages"]) == 25

    assert (
        state["messages"][0].content
        == "Question 3"
    )


@pytest.mark.asyncio
async def test_graph_receives_previous_turns(
    monkeypatch,
):
    captured = {}

    class FakeLLM:
        def bind_tools(self, definitions):
            return self

        async def ainvoke(self, messages):
            captured["messages"] = messages

            return AIMessage(
                content="Here are cheaper options."
            )

    class FakeClient:
        async def discover_tools(self):
            return []

    @asynccontextmanager
    async def fake_open_client(access_token):
        captured["access_token"] = access_token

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

    result = await agent_graph.run_agent(
        "private-test-token",
        "Show cheaper options",
        history=example_history(),
    )

    messages = captured["messages"]

    assert len(messages) == 4

    assert isinstance(
        messages[0],
        SystemMessage,
    )

    assert isinstance(
        messages[1],
        HumanMessage,
    )

    assert isinstance(
        messages[2],
        AIMessage,
    )

    assert isinstance(
        messages[3],
        HumanMessage,
    )

    assert "No peanuts" in messages[1].content

    assert (
        messages[3].content
        == "Show cheaper options"
    )

    assert (
        captured["access_token"]
        == "private-test-token"
    )

    assert all(
        "private-test-token"
        not in str(message.content)
        for message in messages
    )

    assert result["iteration_count"] == 1

    assert result["stop_reason"] == "completed"

    assert (
        result["final_response"]
        == "Here are cheaper options."
    )
