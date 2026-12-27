
import json
from collections.abc import Sequence
from time import perf_counter
from typing import Any, Literal

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langgraph.graph import END, START, StateGraph
from mcp.shared.exceptions import McpError
from pydantic import ValidationError

from backend.app.agent.discovery_guard import guard_discovery_arguments
from backend.app.agent.discovery_response_guard import (
    NO_MATCH_RESPONSE,
    guard_discovery_response,
)
from backend.app.agent.grounded_discovery import (
    complete_grounded_discovery,
    plan_grounded_discovery,
)
from backend.app.agent.hinglish_response import localize_hinglish_discovery
from backend.app.agent.input_state import build_initial_state
from backend.app.agent.llm_provider import create_llm
from backend.app.agent.mcp_client import (
    MCPClientError,
    TwiggyMCPClient,
    open_twiggy_mcp_client,
)
from backend.app.agent.message_codec import sanitize_text
from backend.app.agent.preference_memory import (
    PreferenceMemoryError,
    apply_user_preferences,
    is_hinglish,
)
from backend.app.agent.prompts import (
    DISCOVERY_SYSTEM_PROMPT,
)
from backend.app.agent.state import (
    AgentState,
    ToolTrace,
)
from backend.app.agent.stream_events import emit_chat_event
from backend.app.agent.tool_registry import (
    build_llm_tool_definitions,
)
from backend.app.core.config import get_settings
from backend.app.schemas.conversation import ConversationContext
from backend.app.services.meal_context_service import (
    MealContext,
    is_context_only_discovery,
    load_meal_context,
    requests_meal_context,
)
from backend.app.services.order_preference_service import OrderPreferences

DISCOVERY_TOOLS = frozenset(
    {
        "search_restaurants",
        "get_menu",
    }
)

MAX_TOOL_RESULT_CHARS = 100_000



def extract_response_text(
    message: AIMessage,
) -> str:

    if isinstance(message.content, str):
        return message.content.strip()

    parts = []

    for block in message.content:
        if isinstance(block, str):
            parts.append(block)

        elif (
            isinstance(block, dict)
            and block.get("type") == "text"
        ):
            text = block.get("text")

            if isinstance(text, str):
                parts.append(text)

    return "\n".join(parts).strip()


def serialize_tool_result(
    payload: dict[str, Any],
) -> str:

    content = json.dumps(
        payload,
        ensure_ascii=False,
        default=str,
        separators=(",", ":"),
    )

    if len(content) > MAX_TOOL_RESULT_CHARS:
        return json.dumps(
            {
                "success": False,
                "error": {
                    "code": "RESULT_TOO_LARGE",
                    "message": (
                        "Request a smaller "
                        "result set."
                    ),
                },
            }
        )

    return content


def error_payload(
    code: str,
    message: str,
) -> dict[str, Any]:

    return {
        "success": False,
        "error": {
            "code": code,
            "message": message,
        },
    }


async def execute_discovery_tool(
    client: TwiggyMCPClient,
    name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:

    if name not in DISCOVERY_TOOLS:
        return error_payload(
            "TOOL_NOT_ALLOWED",
            "This tool is not permitted.",
        )

    try:
        result = await client.call_tool(
            name,
            arguments,
        )

    except (MCPClientError, McpError, TimeoutError):
        return error_payload(
            "MCP_EXECUTION_FAILED",
            "The catalogue tool could not execute.",
        )

    if result.isError:
        return error_payload(
            "MCP_TOOL_ERROR",
            "The catalogue tool rejected the request.",
        )

    payload = result.structuredContent

    if not isinstance(payload, dict):
        return error_payload(
            "INVALID_TOOL_RESULT",
            "Expected structured catalogue data.",
        )

    return payload


async def build_agent_graph(
    client: TwiggyMCPClient,
    *,
    context: ConversationContext | None = None,
    order_preferences: OrderPreferences | None = None,
    meal_context: MealContext | None = None,
) -> Any:

    effective_context = context or ConversationContext()

    context_json = effective_context.model_dump_json(
        exclude={
            "recent_recommendations",
            "pending_confirmation_id",
        }
    )

    system_prompt = (
        DISCOVERY_SYSTEM_PROMPT
        + "\n\nEffective conversation preferences:\n"
        + context_json
        + "\nPreserve these restrictions. "
        "Tool arguments may be tightened by the backend."
    )

    if order_preferences and order_preferences.has_history:
        system_prompt += (
            "\nFor food recommendations based on past orders, "
            "search the current eligible catalogue. "
            "The backend ranks matching dishes using order history. "
            "Do not invent historical orders or change safety constraints."
        )

    settings = get_settings()

    max_iterations = settings.agent_max_iterations

    max_tool_calls = max_iterations

    tools = await client.discover_tools()

    definitions = build_llm_tool_definitions(
        tools,
        allowed_names=DISCOVERY_TOOLS,
    )

    llm = create_llm(settings=settings)

    bound_llm = llm.bind_tools(definitions)

    async def reason_node(
        state: AgentState,
    ) -> dict[str, Any]:

        if (
            state["iteration_count"]
            >= max_iterations
        ):
            return {
                "stop_reason": "iteration_limit",
                "final_response": (
                    "I reached the search limit. "
                    "Please narrow your request."
                ),
            }

        user_message = next(
            (
                entry.content
                for entry in reversed(state["messages"])
                if isinstance(entry, HumanMessage)
                and isinstance(entry.content, str)
            ),
            "",
        )

        from backend.app.agent.grounded_discovery import (
            is_history_only_discovery,
        )

        if (
            state["iteration_count"] == 0
            and (
                is_history_only_discovery(user_message)
                or (
                    meal_context is not None
                    and is_context_only_discovery(user_message)
                )
            )
        ):
            response = AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "search_restaurants",
                        "args": {"limit": 5},
                        "id": (
                            "contextual-food-search"
                            if meal_context is not None
                            else "personalized-history-search"
                        ),
                        "type": "tool_call",
                    }
                ],
            )

        else:
            response = await bound_llm.ainvoke(
                [
                    SystemMessage(
                        content=system_prompt
                    ),
                    *state["messages"],
                ]
            )

        updates: dict[str, Any] = {
            "messages": [response],
            "iteration_count": (
                state["iteration_count"] + 1
            ),
        }

        if not isinstance(response, AIMessage):
            updates["stop_reason"] = (
                "invalid_model_response"
            )

            updates["final_response"] = (
                "I could not process the request."
            )

            return updates

        if response.usage_metadata:
            usage = response.usage_metadata

            updates["input_tokens"] = (
                state.get("input_tokens", 0)
                + usage["input_tokens"]
            )

            updates["output_tokens"] = (
                state.get("output_tokens", 0)
                + usage["output_tokens"]
            )

            updates["model_calls_with_usage"] = (
                state.get("model_calls_with_usage", 0)
                + 1
            )

        if response.invalid_tool_calls:
            updates["stop_reason"] = (
                "invalid_tool_calls"
            )

            updates["final_response"] = (
                "I could not prepare a valid "
                "catalogue request. Please try again."
            )

            return updates

        if not response.tool_calls:
            response_text = (
                extract_response_text(response)
                or "I could not generate an answer."
            )

            protected_response = guard_discovery_response(
                response_text,
                state["messages"],
            )

            updates["final_response"] = protected_response

            if protected_response != response_text:
                updates["messages"] = [
                    response.model_copy(
                        update={"content": protected_response}
                    )
                ]

            updates["stop_reason"] = "completed"

        return updates

    async def tool_node(
        state: AgentState,
    ) -> dict[str, Any]:

        message = state["messages"][-1]

        if not isinstance(message, AIMessage):
            return {
                "stop_reason": "invalid_agent_state",
                "final_response": (
                    "The agent encountered "
                    "an invalid execution state."
                ),
            }

        tool_messages: list[ToolMessage] = []

        traces: list[ToolTrace] = []

        count = state["tool_call_count"]

        grounded_response: str | None = None

        user_message = next(
            (
                entry.content
                for entry in reversed(state["messages"])
                if isinstance(entry, HumanMessage)
                and isinstance(entry.content, str)
            ),
            "",
        )

        for call in message.tool_calls:

            name = call["name"]
            arguments = call["args"]
            call_id = call.get("id")

            if not call_id:
                return {
                    "stop_reason": "invalid_tool_id",
                    "final_response": (
                        "The model generated an "
                        "invalid tool request."
                    ),
                }

            started = perf_counter()

            if count >= max_tool_calls:
                arguments = {}

                payload = error_payload(
                    "TOOL_LIMIT_REACHED",
                    "The tool execution limit "
                    "has been reached.",
                )

            else:
                count += 1

                try:
                    arguments = guard_discovery_arguments(
                        name,
                        arguments,
                        effective_context,
                    )

                except (PreferenceMemoryError, ValidationError):
                    arguments = {}

                    payload = error_payload(
                        "DISCOVERY_ARGUMENTS_REJECTED",
                        "The discovery request violates "
                        "the supported argument requirements.",
                    )

                else:
                    plan = None

                    if len(message.tool_calls) == 1:
                        plan = plan_grounded_discovery(
                            name,
                            arguments,
                            user_message,
                            state.get(
                                "previous_recommendation_ids",
                                [],
                            ),
                            order_preferences=order_preferences,
                            meal_context=meal_context,
                        )

                    if plan is not None:
                        arguments = plan.arguments

                    emit_chat_event(
                        "tool_started",
                        tool_name=name,
                    )

                    tool_started = perf_counter()

                    payload = await execute_discovery_tool(
                        client,
                        name,
                        arguments,
                    )

                    emit_chat_event(
                        "tool_finished",
                        tool_name=name,
                        success=payload.get("success") is True,
                        latency_ms=round(
                            (perf_counter() - tool_started) * 1000,
                            2,
                        ),
                    )

                    if plan is not None:
                        grounded = complete_grounded_discovery(
                            name,
                            payload,
                            plan,
                        )

                        if grounded is not None:
                            payload = grounded.payload
                            grounded_response = grounded.response

            latency_ms = (
                perf_counter() - started
            ) * 1000

            content = serialize_tool_result(
                payload
            )

            serialized_payload = json.loads(
                content
            )

            success = (
                serialized_payload.get("success")
                is True
            )

            if not success:
                grounded_response = None

            traces.append(
                {
                    "tool_name": name,
                    "arguments": arguments,
                    "success": success,
                    "latency_ms": round(
                        latency_ms,
                        2,
                    ),
                }
            )

            tool_messages.append(
                ToolMessage(
                    content=content,
                    tool_call_id=call_id,
                    name=name,
                )
            )

        updates: dict[str, Any] = {
            "messages": tool_messages,
            "tool_call_count": count,
            "tool_traces": [
                *state["tool_traces"],
                *traces,
            ],
        }

        if grounded_response is not None:
            updates["messages"] = [
                *tool_messages,
                AIMessage(content=grounded_response),
            ]

            updates["grounded_response_generated"] = True
            updates["final_response"] = grounded_response
            updates["stop_reason"] = "completed"

        return updates

    def route_after_reason(
        state: AgentState,
    ) -> Literal["tools", "finish", "end"]:

        if state["stop_reason"] is not None:
            return "end"

        message = state["messages"][-1]

        if (
            isinstance(message, AIMessage)
            and message.tool_calls
        ):
            if (
                state["iteration_count"]
                >= max_iterations
                or state["tool_call_count"]
                >= max_tool_calls
            ):
                return "finish"

            return "tools"

        return "finish"

    def route_after_tools(
        state: AgentState,
    ) -> Literal["reason", "end"]:

        if state["stop_reason"] is not None:
            return "end"

        return "reason"

    def finish_node(
        state: AgentState,
    ) -> dict[str, Any]:

        return {
            "stop_reason": "execution_limit",
            "final_response": (
                "I reached the execution limit "
                "before completing your request. "
                "Please try a more specific search."
            ),
        }

    graph = StateGraph(AgentState)

    graph.add_node("reason", reason_node)

    graph.add_node("tools", tool_node)

    graph.add_node("finish", finish_node)

    graph.add_edge(START, "reason")

    graph.add_conditional_edges(
        "reason",
        route_after_reason,
        {
            "tools": "tools",
            "finish": "finish",
            "end": END,
        },
    )

    graph.add_conditional_edges(
        "tools",
        route_after_tools,
        {
            "reason": "reason",
            "end": END,
        },
    )

    graph.add_edge("finish", END)

    return graph.compile()


async def run_agent(
    access_token: str,
    user_message: str,
    *,
    history: Sequence[BaseMessage] | None = None,
    context: ConversationContext | None = None,
    order_preferences: OrderPreferences | None = None,
    default_city: str | None = None,
) -> AgentState:

    initial_state = build_initial_state(
        user_message,
        history=history,
        secrets=(access_token,),
    )

    previous_context = context or ConversationContext()

    initial_state["previous_recommendation_ids"] = [
        item.dish_id
        for item in previous_context.recent_recommendations
    ]

    effective_context = previous_context

    preference_messages = (
        initial_state["messages"]
        if context is None
        else initial_state["messages"][-1:]
    )

    try:
        for message in preference_messages:
            if (
                isinstance(message, HumanMessage)
                and isinstance(message.content, str)
            ):
                effective_context = apply_user_preferences(
                    effective_context,
                    message.content,
                )

    except PreferenceMemoryError as exc:
        initial_state["conversation_context"] = previous_context

        initial_state["stop_reason"] = "clarification_required"

        initial_state["final_response"] = (
            f"{exc}. Please restate your complete request "
            "with all dietary and allergy restrictions."
        )

        return initial_state

    except ValidationError:
        initial_state["conversation_context"] = previous_context

        initial_state["stop_reason"] = "clarification_required"

        initial_state["final_response"] = (
            "Please clarify your complete food request "
            "and its preference limits."
        )

        return initial_state

    initial_state["conversation_context"] = effective_context

    meal_context = None

    if requests_meal_context(user_message):
        meal_context = await load_meal_context(
            effective_context.city or default_city,
            weather_requested=(
                "weather" in user_message.casefold()
            ),
        )

    settings = get_settings()

    async with open_twiggy_mcp_client(
        access_token
    ) as client:

        graph = await build_agent_graph(
            client,
            context=effective_context,
            **(
                {"order_preferences": order_preferences}
                if order_preferences is not None
                else {}
            ),
            **(
                {"meal_context": meal_context}
                if meal_context is not None
                else {}
            ),
        )

        result = await graph.ainvoke(
            initial_state,
            config={
                "recursion_limit": (
                    settings.agent_max_iterations
                    * 2 + 5
                ),
            },
        )

    result["conversation_context"] = effective_context

    if is_hinglish(user_message) and (
        result.get("grounded_response_generated") is True
        or result["final_response"] == NO_MATCH_RESPONSE
    ):
        result["final_response"] = localize_hinglish_discovery(
            result["final_response"]
        )

    result["final_response"] = sanitize_text(
        result["final_response"],
        secrets=(access_token,),
    )

    return result
