
from decimal import Decimal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)

from backend.app.schemas.auth import (
    AllergenType,
    DietType,
)


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=150,
    )

    diet: DietType | None = None

    allergens: list[AllergenType] | None = Field(
        default=None,
        max_length=7,
    )

    default_budget: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=10,
        decimal_places=2,
    )

    @field_validator("full_name")
    @classmethod
    def normalize_name(cls, value):
        if value is None:
            raise ValueError("Full name cannot be null")

        value = value.strip()

        if not value:
            raise ValueError("Full name cannot be empty")

        return value

    @field_validator("diet")
    @classmethod
    def validate_diet(cls, value):
        if value is None:
            raise ValueError("Diet cannot be null")

        return value

    @field_validator("allergens")
    @classmethod
    def normalize_allergens(cls, value):
        if value is None:
            raise ValueError("Allergens cannot be null")

        return sorted(set(value))
