
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)

CityType = Literal[
    "Bengaluru",
    "Mumbai",
    "Delhi",
    "Hyderabad",
    "Chennai",
    "Pune",
]


class AddressCreate(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        allow_inf_nan=False,
    )

    label: str = Field(
        min_length=1,
        max_length=50,
    )

    address_line: str = Field(
        min_length=1,
        max_length=500,
    )

    city: CityType

    postal_code: str | None = Field(
        default=None,
        pattern=r"^[1-9][0-9]{5}$",
    )

    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)

    is_default: bool = False


class AddressUpdate(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        allow_inf_nan=False,
    )

    label: str | None = Field(
        default=None,
        min_length=1,
        max_length=50,
    )

    address_line: str | None = Field(
        default=None,
        min_length=1,
        max_length=500,
    )

    city: CityType | None = None

    postal_code: str | None = Field(
        default=None,
        pattern=r"^[1-9][0-9]{5}$",
    )

    lat: float | None = Field(
        default=None,
        ge=-90,
        le=90,
    )

    lng: float | None = Field(
        default=None,
        ge=-180,
        le=180,
    )

    is_default: bool | None = None

    @field_validator(
        "label",
        "address_line",
        "city",
        "lat",
        "lng",
        "is_default",
    )
    @classmethod
    def reject_null(cls, value):
        if value is None:
            raise ValueError("Field cannot be null")

        return value


class AddressResponse(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
    )

    id: UUID
    label: str
    address_line: str
    city: CityType
    postal_code: str | None
    lat: float
    lng: float
    is_default: bool
    created_at: datetime
