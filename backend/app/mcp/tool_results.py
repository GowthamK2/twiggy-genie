
from typing import Any

from pydantic import BaseModel, Field

from backend.app.mcp.commerce_client import (
    CommerceAPIError,
)


class ToolError(BaseModel):
    status_code: int
    code: str
    message: str

    details: dict[str, Any] = Field(
        default_factory=dict
    )


def build_tool_error(
    error: CommerceAPIError,
) -> ToolError:
    return ToolError(
        status_code=error.status_code,
        code=error.code,
        message=error.message,
        details=error.details,
    )
