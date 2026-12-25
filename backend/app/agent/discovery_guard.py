
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field

from backend.app.agent.preference_memory import (
    PreferenceMemoryError,
    merge_eta_limits,
    merge_restrictions,
)
from backend.app.schemas.address import CityType
from backend.app.schemas.auth import (
    AllergenType,
    DietType,
)
from backend.app.schemas.conversation import (
    ConversationContext,
    ConversationRestrictions,
)


class DiscoveryFilters(BaseModel):
    city: CityType | None = None

    diet: DietType | None = None

    exclude_allergens: list[
        AllergenType
    ] | None = Field(
        default=None,
        max_length=7,
    )

    max_price: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=10,
        decimal_places=2,
    )

    min_spice: int | None = Field(
        default=None,
        ge=0,
        le=5,
        strict=True,
    )

    max_eta_minutes: int | None = Field(
        default=None,
        ge=1,
        le=180,
        strict=True,
    )


FILTER_KEYS = frozenset(
    DiscoveryFilters.model_fields
)

COMMON_ARGUMENTS = FILTER_KEYS | {
    "query",
    "address_id",
    "limit",
    "offset",
}

TOOL_ARGUMENTS = {
    "search_restaurants": (
        COMMON_ARGUMENTS | {"cuisine"}
    ),
    "get_menu": (
        COMMON_ARGUMENTS | {"restaurant_id"}
    ),
}


def guard_discovery_arguments(
    tool_name: str,
    arguments: dict[str, Any],
    context: ConversationContext,
) -> dict[str, Any]:
    """Enforce conversation safety before discovery tools."""

    allowed_arguments = TOOL_ARGUMENTS.get(
        tool_name
    )

    if allowed_arguments is None:
        raise PreferenceMemoryError(
            "Discovery tool is not permitted"
        )

    unexpected = (
        set(arguments) - allowed_arguments
    )

    if unexpected:
        raise PreferenceMemoryError(
            "Unexpected discovery arguments"
        )

    requested = DiscoveryFilters.model_validate(
        {
            key: value
            for key, value in arguments.items()
            if key in FILTER_KEYS
        }
    )

    restrictions = merge_restrictions(
        context.restrictions,
        ConversationRestrictions(
            diet=requested.diet,
            exclude_allergens=(
                requested.exclude_allergens or []
            ),
            max_total=requested.max_price,
        ),
    )

    effective_city = (
        context.city or requested.city
    )

    effective_spice = max(
        context.min_spice,
        requested.min_spice or 0,
    )

    effective_eta = merge_eta_limits(
        context.max_eta_minutes,
        requested.max_eta_minutes,
    )

    guarded = {
        key: value
        for key, value in arguments.items()
        if (
            key not in FILTER_KEYS
            and value is not None
        )
    }

    if effective_city is not None:
        guarded["city"] = effective_city

    if restrictions.diet is not None:
        guarded["diet"] = restrictions.diet

    if restrictions.exclude_allergens:
        guarded["exclude_allergens"] = (
            restrictions.exclude_allergens
        )

    if restrictions.max_total is not None:
        guarded["max_price"] = str(
            restrictions.max_total
        )

    if (
        effective_spice > 0
        or requested.min_spice is not None
    ):
        guarded["min_spice"] = effective_spice

    if effective_eta is not None:
        guarded["max_eta_minutes"] = (
            effective_eta
        )

    return guarded
