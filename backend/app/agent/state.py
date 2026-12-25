
from typing import Annotated, Any, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


class ToolTrace(TypedDict):
    tool_name: str
    arguments: dict[str, Any]
    success: bool
    latency_ms: float


class AgentState(TypedDict):
    messages: Annotated[
        list[BaseMessage],
        add_messages,
    ]

    iteration_count: int

    tool_call_count: int

    tool_traces: list[ToolTrace]

    final_response: str

    stop_reason: str | None
