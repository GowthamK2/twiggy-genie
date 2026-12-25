
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from mcp import ClientSession
from mcp.client.streamable_http import (
    streamablehttp_client,
)
from mcp.types import CallToolResult, Tool

from backend.app.core.config import get_settings

MANDATORY_TOOLS = frozenset(
    {
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    }
)


class MCPClientError(RuntimeError):
    """MCP client operation failed."""


class TwiggyMCPClient:
    def __init__(
        self,
        session: ClientSession,
    ) -> None:
        self._session = session
        self._tools: dict[str, Tool] = {}

    async def discover_tools(
        self,
    ) -> list[Tool]:

        discovered: dict[str, Tool] = {}

        cursor = None
        seen_cursors: set[str] = set()

        while True:
            response = await self._session.list_tools(
                cursor=cursor
            )

            for tool in response.tools:
                if tool.name in MANDATORY_TOOLS:
                    if tool.name in discovered:
                        raise MCPClientError(
                            "Duplicate MCP tool definition"
                        )

                    discovered[tool.name] = tool

            cursor = response.nextCursor

            if not cursor:
                break

            if cursor in seen_cursors:
                raise MCPClientError(
                    "Repeated tool discovery cursor"
                )

            seen_cursors.add(cursor)

            if len(seen_cursors) >= 20:
                raise MCPClientError(
                    "Tool discovery limit exceeded"
                )

        missing = (
            MANDATORY_TOOLS
            - discovered.keys()
        )

        if missing:
            raise MCPClientError(
                "Missing mandatory MCP tools: "
                + ", ".join(sorted(missing))
            )

        self._tools = discovered

        return [
            discovered[name]
            for name in sorted(discovered)
        ]

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
    ) -> CallToolResult:

        if name not in MANDATORY_TOOLS:
            raise MCPClientError(
                "Tool is not permitted"
            )

        if name not in self._tools:
            raise MCPClientError(
                "Tool has not been discovered"
            )

        return await self._session.call_tool(
            name,
            arguments=arguments or {},
        )


@asynccontextmanager
async def open_twiggy_mcp_client(
    access_token: str,
) -> AsyncIterator[TwiggyMCPClient]:

    if not access_token.strip():
        raise MCPClientError(
            "Access token is required"
        )

    settings = get_settings()

    async with streamablehttp_client(
        settings.effective_mcp_server_url,
        headers={
            "Authorization": (
                f"Bearer {access_token}"
            )
        },
        timeout=30,
        sse_read_timeout=60,
    ) as (read, write, _), ClientSession(
        read,
        write,
    ) as session:

        await session.initialize()

        yield TwiggyMCPClient(session)
