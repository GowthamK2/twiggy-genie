
import asyncio
from getpass import getpass

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import (
    streamablehttp_client,
)

BASE_URL = "http://127.0.0.1:8001"
MCP_URL = f"{BASE_URL}/mcp"

EXPECTED_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


async def get_access_token() -> str:
    email = input(
        "Twiggy account email: "
    ).strip()

    password = getpass(
        "Twiggy account password: "
    )

    async with httpx.AsyncClient(
        timeout=30.0,
    ) as client:
        response = await client.post(
            f"{BASE_URL}/api/v1/auth/login",
            json={
                "email": email,
                "password": password,
            },
        )

    if response.status_code != 200:
        raise RuntimeError(
            "Login failed with HTTP "
            f"{response.status_code}. "
            "Verify your credentials."
        )

    token = response.json().get(
        "access_token"
    )

    if not token:
        raise RuntimeError(
            "Access token missing from login response"
        )

    print("Authentication successful")

    return token


async def verify_mcp() -> None:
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

        initialization = (
            await session.initialize()
        )

        print(
            "\nMCP connection initialized"
        )

        print(
            "Protocol version:",
            initialization.protocolVersion,
        )

        print(
            "Server name:",
            initialization.serverInfo.name,
        )

        tools = await session.list_tools()

        names = {
            tool.name
            for tool in tools.tools
        }

        print("\nAvailable MCP tools:")

        for name in sorted(names):
            print(f" - {name}")

        missing = EXPECTED_TOOLS - names
        unexpected = names - EXPECTED_TOOLS

        assert not missing, missing
        assert not unexpected, unexpected

        assert len(tools.tools) == 8

        print(
            "\nAll eight mandatory tools registered"
        )

        result = await session.call_tool(
            "view_cart",
            arguments={},
        )

        assert not result.isError

        data = result.structuredContent

        assert data is not None
        assert data["success"], data

        print(
            "\nAuthenticated cart retrieval successful"
        )

        print(
            "Cart item count:",
            data["cart"]["item_count"],
        )

        print(
            "Cart total:",
            data["cart"]["total"],
        )

        print(
            "\nMCP CONNECTIVITY VERIFIED"
        )


if __name__ == "__main__":
    asyncio.run(verify_mcp())
