
from typing import Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
)


class TrustedApprovalRequest(BaseModel):
    """Approval submitted directly by the user.

    Never expose this schema as an MCP tool
    or send its contents to an LLM.
    """

    model_config = ConfigDict(
        extra="forbid",
    )

    confirmation_id: UUID

    approved: Literal[True]

    approval_step: int = Field(
        ge=1,
        le=2,
        strict=True,
    )

    password: SecretStr = Field(
        min_length=8,
        max_length=128,
    )
