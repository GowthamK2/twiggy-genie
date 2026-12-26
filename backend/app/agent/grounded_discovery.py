import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from backend.app.agent.recommendations import (
    MAX_RECOMMENDATIONS,
)
from backend.app.schemas.catalogue import (
    DishSearchResponse,
    DishSearchResult,
)
from backend.app.schemas.conversation import (
    RecentRecommendation,
)

RESULT_FIELDS = {
    "search_restaurants": "matching_dishes",
    "get_menu": "menu",
}


@dataclass(frozen=True)
class GroundedDiscoveryPlan:
    arguments: dict[str, Any]
    display_limit: int
    exclude_dish_ids: frozenset[str]


@dataclass(frozen=True)
class GroundedDiscoveryResult:
    payload: dict[str, Any]
    response: str


def is_simple_discovery(message: str) -> bool:
    """Identify straightforward English dish searches."""

    text = message.strip().lower()

    if not re.match(
        r"^(?:please\s+)?"
        r"(?:find|search|show|list|recommend|suggest)\b",
        text,
    ):
        return False

    if not re.search(
        r"\b(?:food|dish|dishes|meal|meals|"
        r"option|options)\b",
        text,
    ):
        return False

    # Leave requests requiring richer reasoning or
    # unsupported commerce actions to the normal graph.
    return not bool(
        re.search(
            r"\b(?:order|cart|checkout|buy|purchase|"
            r"pay|cancel|track|compare|versus|"
            r"why|how|address)\b",
            text,
        )
    )


def requests_more_options(message: str) -> bool:
    """Detect an explicit request for additional dishes."""

    return bool(
        re.search(
            r"\b(?:more|other|different|additional|"
            r"another|new)\s+"
            r"(?:option|options|dish|dishes|meal|meals)\b",
            message,
            flags=re.IGNORECASE,
        )
    )


def plan_grounded_discovery(
    tool_name: str,
    arguments: dict[str, Any],
    user_message: str,
    previous_dish_ids: Sequence[str] = (),
) -> GroundedDiscoveryPlan | None:
    """Prepare a bounded discovery request."""

    if tool_name not in RESULT_FIELDS:
        return None

    if not is_simple_discovery(user_message):
        return None

    limit = arguments.get("limit", 5)

    if (
        type(limit) is not int
        or not 1 <= limit <= MAX_RECOMMENDATIONS
    ):
        return None

    prepared = dict(arguments)

    query = prepared.get("query")
    spice = prepared.get("min_spice")

    # Generic "spicy food" is represented by min_spice,
    # not an additional dish-name keyword.
    if (
        isinstance(query, str)
        and query.strip().casefold() == "spicy"
        and type(spice) is int
        and spice >= 3
        and re.search(
            r"\bspicy\s+"
            r"(?:(?:vegetarian|veg|jain|eggetarian|"
            r"non-vegetarian|nonvegetarian)\s+)?"
            r"(?:food|dish|dishes|meal|meals|option|options)\b",
            user_message,
            flags=re.IGNORECASE,
        )
    ):
        prepared.pop("query")

    prepared.setdefault("limit", limit)
    prepared.setdefault("offset", 0)

    excluded_ids: frozenset[str] = frozenset()

    if requests_more_options(user_message):
        excluded_ids = frozenset(
            previous_dish_ids[:MAX_RECOMMENDATIONS]
        )

    if excluded_ids:
        # Search using the current filters. Old pagination
        # may be invalid after a budget or preference change.
        prepared["offset"] = 0

        # Fetch enough candidates to remove previously
        # shown IDs without requiring another LLM search.
        prepared["limit"] = min(
            100,
            limit + len(excluded_ids),
        )

    return GroundedDiscoveryPlan(
        arguments=prepared,
        display_limit=limit,
        exclude_dish_ids=excluded_ids,
    )


def select_recommendations(
    catalogue: DishSearchResponse,
    plan: GroundedDiscoveryPlan,
) -> list[DishSearchResult]:
    """Select valid, unique and fresh catalogue results."""

    selected: list[DishSearchResult] = []
    seen_ids = set(plan.exclude_dish_ids)

    for item in catalogue.items:
        if item.id in seen_ids:
            continue

        try:
            RecentRecommendation.model_validate(
                {
                    "dish_id": item.id,
                    "name": item.name,
                    "price": item.price,
                }
            )

        except ValidationError:
            continue

        selected.append(item)
        seen_ids.add(item.id)

        if len(selected) >= plan.display_limit:
            break

    return selected


def render_grounded_response(
    catalogue: DishSearchResponse,
    selected: Sequence[DishSearchResult],
    *,
    additional: bool = False,
) -> str:
    """Render prices and safety information from catalogue data."""

    lines: list[str] = []

    if not selected:
        if additional:
            lines.append(
                "No additional matching dishes were "
                "returned in this search page."
            )

        else:
            lines.append(
                "No matching dishes were returned "
                "in this search page."
            )

        lines.append(
            "Your existing restrictions have not been relaxed."
        )

        return "\n\n".join(lines)

    heading = (
        "Here are additional matching dishes"
        if additional
        else "Here are matching dishes"
    )

    if catalogue.effective_max_price is not None:
        heading += (
            f" within the effective budget of "
            f"₹{catalogue.effective_max_price:.2f} per dish"
        )

    lines.append(f"{heading}:")

    if catalogue.effective_allergens:
        excluded = ", ".join(
            catalogue.effective_allergens
        )

        lines.append(
            f"Catalogue allergen exclusions: {excluded}."
        )

    for index, item in enumerate(selected, start=1):
        allergens = (
            ", ".join(item.allergens)
            if item.allergens
            else "None listed"
        )

        dish_name = " ".join(
            item.name.split()
        )

        restaurant_name = " ".join(
            item.restaurant_name.split()
        )

        lines.append(
            f"{index}. **{dish_name}** — "
            f"₹{item.price:.2f}\n"
            f"   - Restaurant: {restaurant_name}\n"
            f"   - City: {item.city}\n"
            f"   - Cuisine: {item.cuisine}\n"
            f"   - Diet: {item.veg_type}\n"
            f"   - Spice level: {item.spice_level}/5\n"
            f"   - Catalogue allergens: {allergens}"
            f"   - Dish ID: {item.id}"
        )

        if (
            catalogue.eta_available
            and item.eta_minutes is not None
        ):
            lines[-1] += (
                f"\n   - Estimated delivery: "
                f"{item.eta_minutes} minutes"
            )

    lines.append(
        "Allergen information reflects catalogue records only. "
        "It does not guarantee the absence of allergens, "
        "undeclared ingredients or cross-contamination."
    )

    lines.append(
        "Individual dish prices do not include all possible "
        "checkout charges."
    )

    return "\n\n".join(lines)


def complete_grounded_discovery(
    tool_name: str,
    payload: dict[str, Any],
    plan: GroundedDiscoveryPlan,
) -> GroundedDiscoveryResult | None:
    """Validate and project successful structured tool results."""

    field = RESULT_FIELDS.get(tool_name)

    if field is None:
        return None

    if payload.get("success") is not True:
        return None

    try:
        catalogue = DishSearchResponse.model_validate(
            payload.get(field)
        )

    except ValidationError:
        return None

    # Give the bounded LLM graph an opportunity to
    # inspect an empty search and correct redundant filters.
    if not catalogue.items:
        return None

    selected = select_recommendations(
        catalogue,
        plan,
    )

    projected = catalogue.model_copy(
        update={"items": selected}
    )

    # Internal agent projection only.
    # The external MCP tool contract remains unchanged.
    compact_payload = {
        "success": True,
        field: projected.model_dump(
            mode="json",
            exclude_none=True,
        ),
    }

    response = render_grounded_response(
        catalogue,
        selected,
        additional=bool(
            plan.exclude_dish_ids
        ),
    )

    return GroundedDiscoveryResult(
        payload=compact_payload,
        response=response,
    )