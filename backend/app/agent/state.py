
from typing import Annotated, Any, NotRequired, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages

from backend.app.schemas.conversation import ConversationContext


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

    conversation_context: NotRequired[ConversationContext]
    previous_recommendation_ids: NotRequired[list[str]]
    grounded_response_generated: NotRequired[bool]
