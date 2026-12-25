
import asyncio
from time import perf_counter
from typing import Literal

from langchain_core.messages import (
    HumanMessage,
    SystemMessage,
)
from pydantic import BaseModel, Field

from backend.app.agent.llm_provider import (
    ProviderName,
    create_llm,
)


class search_restaurants(BaseModel):
    """Search for food matching user restrictions."""

    city: Literal[
        "Chennai",
        "Bengaluru",
        "Mumbai",
        "Delhi",
        "Hyderabad",
        "Pune",
    ]

    diet: Literal[
        "veg",
        "nonveg",
        "egg",
        "jain",
    ]

    exclude_allergens: list[str] = Field(
        default_factory=list
    )

    max_price: int = Field(gt=0)

    min_spice: int = Field(
        ge=0,
        le=5,
    )


async def verify_provider(
    provider: ProviderName,
) -> None:

    print(f"\n{provider.upper()} INFERENCE TEST")
    print("-" * 50)

    llm = create_llm(provider)

    # Test 1: Basic text generation.

    started = perf_counter()

    response = await llm.ainvoke(
        [
            SystemMessage(
                content=(
                    "Follow the user's instruction. "
                    "Keep your response concise."
                )
            ),
            HumanMessage(
                content=(
                    "Reply with exactly "
                    "TWIGGY_READY"
                )
            ),
        ]
    )

    elapsed = perf_counter() - started

    assert response.content, (
        "Empty model response"
    )

    print("[PASS] Text generation")

    print(
        "Generation latency:",
        f"{elapsed:.2f}s",
    )

    # Test 2: Structured tool selection.

    tool_enabled_llm = llm.bind_tools(
        [search_restaurants]
    )

    started = perf_counter()

    response = await tool_enabled_llm.ainvoke(
        [
            SystemMessage(
                content=(
                    "You are Twiggy Genie, a food "
                    "discovery assistant. "
                    "Use the search_restaurants tool "
                    "for food discovery requests. "
                    "Map vegetarian to veg. "
                    "Map spicy to min_spice 3. "
                    "Map no peanuts to the peanut "
                    "allergen. "
                    "Preserve the user's budget. "
                    "Do not invent restaurant data."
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
    )

    elapsed = perf_counter() - started

    assert not response.invalid_tool_calls, (
        "Invalid structured tool calls"
    )

    assert len(response.tool_calls) == 1, (
        "Expected exactly one tool call"
    )

    tool_call = response.tool_calls[0]

    assert (
        tool_call["name"]
        == "search_restaurants"
    )

    arguments = (
        search_restaurants.model_validate(
            tool_call["args"]
        )
    )

    assert arguments.city == "Chennai"

    assert arguments.diet == "veg"

    assert (
        "peanut"
        in arguments.exclude_allergens
    )

    assert arguments.max_price == 300

    assert arguments.min_spice == 3

    print("[PASS] Correct tool selected")

    print("[PASS] City preserved")

    print("[PASS] Dietary restriction preserved")

    print("[PASS] Allergen restriction preserved")

    print("[PASS] Budget preserved")

    print("[PASS] Spice preference preserved")

    print(
        "\nStructured tool arguments:"
    )

    print(
        arguments.model_dump_json(
            indent=2
        )
    )

    print(
        "Tool selection latency:",
        f"{elapsed:.2f}s",
    )

    print(
        f"\n{provider.upper()} "
        "INFERENCE VERIFIED"
    )


async def main() -> None:

    print(
        "\nTWIGGY GENIE — LLM INFERENCE TEST"
    )

    await verify_provider("groq")

    await verify_provider("gemini")

    print(
        "\nDUAL PROVIDER INFERENCE VERIFIED"
    )


if __name__ == "__main__":
    asyncio.run(main())
