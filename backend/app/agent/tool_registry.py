
import json
from copy import deepcopy
from typing import Any

from mcp.types import Tool

from backend.app.agent.mcp_client import (
    MANDATORY_TOOLS,
    MCPClientError,
)


def schema_allows_null(
    schema: dict[str, Any],
) -> bool:

    schema_type = schema.get("type")

    if schema_type == "null":
        return True

    if (
        isinstance(schema_type, list)
        and "null" in schema_type
    ):
        return True

    for keyword in ("anyOf", "oneOf"):

        variants = schema.get(keyword, [])

        if any(
            schema_allows_null(variant)
            for variant in variants
            if isinstance(variant, dict)
        ):
            return True

    return False


def enrich_parameter_descriptions(
    schema: dict[str, Any],
) -> dict[str, Any]:

    properties = schema.get(
        "properties",
        {},
    )

    required = set(
        schema.get("required", [])
    )

    for name, parameter in properties.items():

        if not isinstance(parameter, dict):
            continue

        if name in required:
            continue

        if schema_allows_null(parameter):
            continue

        existing_description = parameter.get(
            "description",
            "",
        )

        guidance = (
            "Optional parameter. "
            "Omit this parameter when not needed. "
            "Do not pass null."
        )

        if (
            "default" in parameter
            and parameter["default"] is not None
        ):
            default_value = json.dumps(
                parameter["default"],
                ensure_ascii=False,
            )

            guidance += (
                f" Default value: {default_value}."
            )

        parameter["description"] = (
            f"{existing_description} {guidance}"
        ).strip()

    return schema


def convert_mcp_tool(
    tool: Tool,
) -> dict[str, Any]:

    if tool.name not in MANDATORY_TOOLS:
        raise MCPClientError(
            "Unsupported MCP tool definition"
        )

    schema = deepcopy(tool.inputSchema)

    if schema.get("type") != "object":
        raise MCPClientError(
            "Tool input schema must be an object"
        )

    schema = enrich_parameter_descriptions(
        schema
    )

    description = (
        tool.description
        or f"Execute {tool.name}"
    )

    description += (
        "\nOmit unused optional arguments. "
        "Never supply null for a non-nullable "
        "parameter. Follow all argument types "
        "and constraints."
    )

    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": description,
            "parameters": schema,
        },
    }


def build_llm_tool_definitions(
    tools: list[Tool],
    *,
    allowed_names: frozenset[str] | None = None,
) -> list[dict[str, Any]]:

    permitted_names = (
        MANDATORY_TOOLS
        if allowed_names is None
        else allowed_names
    )

    if not permitted_names.issubset(
        MANDATORY_TOOLS
    ):
        raise MCPClientError(
            "Invalid tool allowlist"
        )

    definitions = [
        convert_mcp_tool(tool)
        for tool in tools
        if tool.name in permitted_names
    ]

    discovered_names = {
        definition["function"]["name"]
        for definition in definitions
    }

    missing = (
        permitted_names - discovered_names
    )

    if missing:
        raise MCPClientError(
            "Requested tool definitions missing"
        )

    return definitions
