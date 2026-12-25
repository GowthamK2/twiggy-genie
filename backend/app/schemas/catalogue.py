
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from backend.app.schemas.address import CityType
from backend.app.schemas.auth import AllergenType, DietType

SortType = Literal[
    "recommended",
    "price_asc",
    "rating_desc",
    "eta_asc",
]


class RestaurantSearchParams(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    city: CityType | None = None
    query: str | None = Field(default=None, max_length=150)
    cuisine: str | None = Field(default=None, max_length=100)
    open_only: bool = True

    min_rating: float = Field(default=0, ge=0, le=5)

    price_band: int | None = Field(
        default=None, ge=1, le=4
    )

    limit: int = Field(default=20, ge=1, le=100)
    offset: int = Field(default=0, ge=0)


class DishSearchParams(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    city: CityType | None = None
    restaurant_id: str | None = Field(
        default=None, max_length=4
    )

    address_id: UUID | None = None

    query: str | None = Field(default=None, max_length=150)
    cuisine: str | None = Field(default=None, max_length=100)

    diet: DietType | None = None

    exclude_allergens: list[AllergenType] = Field(
        default_factory=list,
        max_length=7,
    )

    max_price: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=10,
        decimal_places=2,
    )

    min_spice: int = Field(default=0, ge=0, le=5)

    max_eta_minutes: int | None = Field(
        default=None, ge=1, le=180
    )

    sort_by: SortType = "recommended"

    limit: int = Field(default=20, ge=1, le=100)
    offset: int = Field(default=0, ge=0)


class RestaurantResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    city: str
    cuisine: str
    description: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int


class DishResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: Decimal
    prep_minutes: int
    rating: float


class DishSearchResult(DishResponse):
    restaurant_name: str
    city: str
    cuisine: str

    distance_km: float | None = None
    travel_minutes: int | None = None
    eta_minutes: int | None = None


class RestaurantSearchResponse(BaseModel):
    items: list[RestaurantResponse]
    total: int
    limit: int
    offset: int


class DishSearchResponse(BaseModel):
    items: list[DishSearchResult]
    total: int
    limit: int
    offset: int
    effective_allergens: list[str]
    effective_max_price: Decimal | None
    eta_available: bool
