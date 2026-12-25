
import asyncio
from time import perf_counter

from backend.app.agent.graph import run_agent
from backend.app.core.config import get_settings
from backend.scripts.verify_mcp import (
    get_access_token,
)


async def main() -> None:

    settings = get_settings()

    print(
        "\nTWIGGY GENIE — LANGGRAPH AGENT"
    )

    print(
        "Provider:",
        settings.llm_provider,
    )

    access_token = await get_access_token()

    request = input(
        "\nEnter food discovery request: "
    ).strip()

    if not request:
        request = (
            "Find spicy vegetarian food "
            "in Chennai under Rs.300. "
            "No peanuts."
        )

    started = perf_counter()

    result = await run_agent(
        access_token,
        request,
    )

    elapsed = perf_counter() - started

    print("\nAGENT EXECUTION TRACE")
    print("=" * 60)

    for index, trace in enumerate(
        result["tool_traces"],
        start=1,
    ):
        print(
            f"\nTool {index}:",
            trace["tool_name"],
        )

        print(
            "Arguments:",
            trace["arguments"],
        )

        print(
            "Success:",
            trace["success"],
        )

        print(
            "Latency:",
            f'{trace["latency_ms"]:.2f}ms',
        )

    print("\nFINAL AGENT RESPONSE")
    print("=" * 60)

    print(result["final_response"])

    print("\nEXECUTION METRICS")
    print("=" * 60)

    print(
        "Reasoning iterations:",
        result["iteration_count"],
    )

    print(
        "Tool calls:",
        result["tool_call_count"],
    )

    print(
        "Stop reason:",
        result["stop_reason"],
    )

    print(
        "Total execution latency:",
        f"{elapsed:.2f}s",
    )

    assert result["final_response"]

    assert (
        result["iteration_count"]
        <= settings.agent_max_iterations
    )

    assert (
        result["tool_call_count"]
        <= settings.agent_max_iterations
    )

    assert all(
        trace["tool_name"]
        in {
            "search_restaurants",
            "get_menu",
        }
        for trace in result["tool_traces"]
    )

    print(
        "\n[PASS] Agent execution completed "
        "within configured limits"
    )


if __name__ == "__main__":
    asyncio.run(main())
