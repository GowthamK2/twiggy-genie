from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.app.schemas.address import CityType
from backend.app.schemas.auth import AllergenType


class EvalTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diet: Literal[
        "veg",
        "jain",
        "eggetarian",
        "nonveg",
    ]

    allergens: list[AllergenType] = Field(
        max_length=7,
    )

    city: CityType

    budget: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=10,
        decimal_places=2,
    )


class EvalTokenResponse(BaseModel):
    token: str