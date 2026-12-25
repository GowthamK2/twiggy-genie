
from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    field_validator,
)

DietType = Literal["veg", "nonveg", "egg", "jain"]

AllergenType = Literal[
    "dairy",
    "gluten",
    "soy",
    "peanut",
    "tree_nut",
    "egg",
    "shellfish",
]


class SignupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr

    full_name: str = Field(
        min_length=1,
        max_length=150,
    )

    password: SecretStr

    diet: DietType

    allergens: list[AllergenType] = Field(
        max_length=7,
    )

    default_budget: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=10,
        decimal_places=2,
    )

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("full_name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("Full name cannot be empty")

        return value

    @field_validator("password")
    @classmethod
    def check_password(
        cls,
        value: SecretStr,
    ) -> SecretStr:
        length = len(value.get_secret_value())

        if not 8 <= length <= 128:
            raise ValueError(
                "Password must contain 8 to 128 characters"
            )

        return value

    @field_validator("allergens")
    @classmethod
    def normalize_allergens(
        cls,
        value: list[AllergenType],
    ) -> list[AllergenType]:
        return sorted(set(value))


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: SecretStr

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("password")
    @classmethod
    def check_password(
        cls,
        value: SecretStr,
    ) -> SecretStr:
        if not 1 <= len(value.get_secret_value()) <= 128:
            raise ValueError("Invalid password length")

        return value


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    full_name: str
    diet: DietType
    allergens: list[AllergenType]
    default_budget: Decimal | None
    is_active: bool
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


class AuthResponse(TokenResponse):
    user: UserResponse
