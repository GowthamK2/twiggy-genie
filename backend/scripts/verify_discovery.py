
import asyncio

from mcp import ClientSession
from mcp.client.streamable_http import (
    streamablehttp_client,
)

from backend.scripts.verify_mcp import (
    MCP_URL,
    get_access_token,
)


async def verify_discovery() -> None:
    token = await get_access_token()

    async with streamablehttp_client(
        MCP_URL,
        headers={
            "Authorization": f"Bearer {token}",
        },
    ) as (
        read_stream,
        write_stream,
        _,
    ), ClientSession(
        read_stream,
        write_stream,
    ) as session:

        await session.initialize()

        tools = await session.list_tools()

        names = {
            tool.name
            for tool in tools.tools
        }

        assert "search_restaurants" in names
        assert "get_menu" in names

        print("\nDiscovery tools registered")

        result = await session.call_tool(
            "search_restaurants",
            arguments={
                "city": "Chennai",
                "diet": "veg",
                "exclude_allergens": [
                    "peanut"
                ],
                "max_price": 300,
                "min_spice": 3,
                "limit": 10,
            },
        )

        assert not result.isError

        data = result.structuredContent

        assert data is not None, result.content
        assert data["success"], data

        dishes = data["matching_dishes"]

        assert dishes["total"] > 0
        assert dishes["items"]

        print(
            "\nEligible matching dishes:",
            dishes["total"],
        )

        for dish in dishes["items"]:
            assert dish["veg_type"] == "veg"

            assert (
                "peanut"
                not in dish["allergens"]
            )

            assert float(dish["price"]) <= 300

            assert dish["spice_level"] >= 3

            print(
                dish["id"],
                dish["name"],
                f"Rs.{dish['price']}",
                dish["restaurant_id"],
            )

        restaurant_id = (
            dishes["items"][0]["restaurant_id"]
        )

        print(
            "\nTesting restaurant:",
            restaurant_id,
        )

        menu_result = await session.call_tool(
            "get_menu",
            arguments={
                "restaurant_id": restaurant_id,
                "city": "Chennai",
                "diet": "veg",
                "exclude_allergens": [
                    "peanut"
                ],
                "max_price": 300,
            },
        )

        assert not menu_result.isError

        menu_data = (
            menu_result.structuredContent
        )

        assert menu_data is not None
        assert menu_data["success"], menu_data

        menu = menu_data["menu"]

        assert menu["items"]

        for dish in menu["items"]:
            assert (
                dish["restaurant_id"]
                == restaurant_id
            )

            assert dish["veg_type"] == "veg"

            assert (
                "peanut"
                not in dish["allergens"]
            )

            assert float(dish["price"]) <= 300

        print(
            "Eligible menu dishes:",
            menu["total"],
        )

        print(
            "\nDIET FILTER: PASSED"
        )

        print(
            "ALLERGEN FILTER: PASSED"
        )

        print(
            "PRICE FILTER: PASSED"
        )

        print(
            "RESTAURANT FILTER: PASSED"
        )

        print(
            "\nMCP DISCOVERY VERIFIED"
        )


if __name__ == "__main__":
    asyncio.run(verify_discovery())
