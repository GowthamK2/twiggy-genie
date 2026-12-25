
import asyncio
from decimal import Decimal
from time import perf_counter

from langchain_core.messages import (
    HumanMessage,
    SystemMessage,
)

from backend.app.agent.llm_provider import (
    create_llm,
)
from backend.app.agent.mcp_client import (
    open_twiggy_mcp_client,
)
from backend.app.agent.tool_registry import (
    build_llm_tool_definitions,
)
from backend.app.core.config import get_settings
from backend.scripts.verify_mcp import (
    get_access_token,
)

DISCOVERY_TOOLS = frozenset(
    {
        "search_restaurants",
        "get_menu",
    }
)


async def verify_llm_mcp() -> None:

    print(
        "\nTWIGGY GENIE — REAL LLM + MCP TEST"
    )

    settings = get_settings()

    print(
        "Provider:",
        settings.llm_provider,
    )

    access_token = await get_access_token()

    async with open_twiggy_mcp_client(
        access_token
    ) as client:

        tools = await client.discover_tools()

        print(
            "\n[PASS] Authenticated MCP connection"
        )

        assert len(tools) == 8

        print(
            "[PASS] All eight MCP tools discovered"
        )

        for tool in tools:
            print(f" - {tool.name}")

        definitions = build_llm_tool_definitions(
            tools,
            allowed_names=DISCOVERY_TOOLS,
        )

        assert len(definitions) == 2

        print(
            "\n[PASS] Dynamic tool schemas converted"
        )

        llm = create_llm()

        tool_enabled_llm = llm.bind_tools(
            definitions
        )

        print(
            "[PASS] Actual MCP schemas bound to LLM"
        )

        messages = [
            SystemMessage(
                content=(
                    "You are Twiggy Genie, a food "
                    "discovery assistant. "
                    "Use search_restaurants to "
                    "discover eligible dishes. "
                    "Map vegetarian to veg. "
                    "Map spicy to min_spice 3. "
                    "Map no peanuts to peanut. "
                    "Preserve the budget. "
                    "Set limit to 10. "
                    "Do not invent catalogue data. "
                    "Use exactly one discovery tool."
                )
            ),
            HumanMessage(
                content=(
                    "Find spicy vegetarian food "
                    "in Chennai under Rs.300. "
                    "No peanuts."
                )
            ),
        ]

        started = perf_counter()

        response = await tool_enabled_llm.ainvoke(
            messages
        )

        inference_latency = (
            perf_counter() - started
        )

        assert not response.invalid_tool_calls

        assert len(response.tool_calls) == 1

        tool_call = response.tool_calls[0]

        tool_name = tool_call["name"]
        arguments = tool_call["args"]

        assert tool_name == "search_restaurants"

        assert arguments["city"] == "Chennai"
        assert arguments["diet"] == "veg"

        assert (
            "peanut"
            in arguments["exclude_allergens"]
        )

        assert Decimal(
            str(arguments["max_price"])
        ) == Decimal(300)

        assert arguments["min_spice"] >= 3

        print(
            "\n[PASS] LLM selected correct MCP tool"
        )

        print("Tool:", tool_name)
        print("Arguments:", arguments)

        print(
            "Inference latency:",
            f"{inference_latency:.2f}s",
        )

        started = perf_counter()

        result = await client.call_tool(
            tool_name,
            arguments,
        )

        tool_latency = (
            perf_counter() - started
        )

        assert not result.isError

        payload = result.structuredContent

        assert payload is not None

        assert payload["success"] is True

        print(
            "\n[PASS] Real MCP execution successful"
        )

        matching = payload["matching_dishes"]

        assert matching["total"] > 0

        dishes = matching["items"]

        assert dishes

        for dish in dishes:

            assert dish["veg_type"] == "veg"

            assert (
                "peanut"
                not in dish["allergens"]
            )

            assert Decimal(
                str(dish["price"])
            ) <= Decimal(300)

            assert dish["spice_level"] >= 3

        print(
            "[PASS] Actual catalogue safety verified"
        )

        print(
            "\nTotal eligible dishes:",
            matching["total"],
        )

        print("\nMatching dishes:")

        for dish in dishes:

            print(
                f'{dish["id"]} | '
                f'{dish["name"]} | '
                f'Rs.{dish["price"]}'
            )

        print(
            "\nMCP execution latency:",
            f"{tool_latency:.2f}s",
        )

        print(
            "Combined inference and tool latency:",
            f"{inference_latency + tool_latency:.2f}s",
        )

    print(
        "\n[PASS] MCP connection closed"
    )

    print(
        "\nREAL LLM + MCP INTEGRATION VERIFIED"
    )


if __name__ == "__main__":
    asyncio.run(verify_llm_mcp())
