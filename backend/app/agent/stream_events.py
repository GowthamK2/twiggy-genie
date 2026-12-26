from collections.abc import Callable
from contextvars import ContextVar
from typing import Any

ChatEvent = tuple[str, dict[str, Any]]

chat_event_sink: ContextVar[
    Callable[[ChatEvent], None] | None
] = ContextVar(
    "chat_event_sink",
    default=None,
)


def emit_chat_event(
    event: str,
    **data: Any,
) -> None:
    sink = chat_event_sink.get()

    if sink is not None:
        sink((event, data))
        