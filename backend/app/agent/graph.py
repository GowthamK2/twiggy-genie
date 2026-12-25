
import json
from time import perf_counter
from typing import Any, Literal

from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langgraph.graph import END, START, StateGraph
from mcp.shared.exceptions import McpError

from backend.app.agent.llm_provider import create_llm
from backend.app.agent.mcp_client import (
    MCPClientError,
    TwiggyMCPClient,
    open_twiggy_mcp_client,
)
from backend.app.agent.prompts import (
    DISCOVERY_SYSTEM_PROMPT,
)
from backend.app.agent.state import (
    AgentState,
    ToolTrace,
)
from backend.app.agent.tool_registry import (
    build_llm_tool_definitions,
)
from backend.app.core.config import get_settings

DISCOVERY_TOOLS = frozenset(
    {
        "search_restaurants",
        "get_menu",
    }
)

MAX_TOOL_RESULT_CHARS = 100_000

MAX_USER_MESSAGE_CHARS = 4000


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
) -> Any:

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

        response = await bound_llm.ainvoke(
            [
                SystemMessage(
                    content=DISCOVERY_SYSTEM_PROMPT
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
            updates["final_response"] = (
                extract_response_text(response)
                or "I could not generate an answer."
            )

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
                payload = error_payload(
                    "TOOL_LIMIT_REACHED",
                    "The tool execution limit "
                    "has been reached.",
                )

            else:
                count += 1

                payload = await execute_discovery_tool(
                    client,
                    name,
                    arguments,
                )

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

        return {
            "messages": tool_messages,
            "tool_call_count": count,
            "tool_traces": [
                *state["tool_traces"],
                *traces,
            ],
        }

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
) -> AgentState:

    message = user_message.strip()

    if not message:
        raise ValueError(
            "User message cannot be empty"
        )

    if len(message) > MAX_USER_MESSAGE_CHARS:
        raise ValueError(
            "User message is too long"
        )

    settings = get_settings()

    initial_state: AgentState = {
        "messages": [
            HumanMessage(content=message)
        ],
        "iteration_count": 0,
        "tool_call_count": 0,
        "tool_traces": [],
        "final_response": "",
        "stop_reason": None,
    }

    async with open_twiggy_mcp_client(
        access_token
    ) as client:

        graph = await build_agent_graph(
            client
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

    return result
