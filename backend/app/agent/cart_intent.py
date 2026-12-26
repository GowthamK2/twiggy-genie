import re
from dataclasses import dataclass
from typing import Literal

from backend.app.schemas.cart import AddCartItemRequest
from backend.app.schemas.conversation import (
    ConversationContext,
    RecentRecommendation,
)

CartIntentKind = Literal[
    "not_applicable",
    "view_cart",
    "add_to_cart",
    "clarification_required",
]


ORDINALS = {
    "first": 1,
    "second": 2,
    "third": 3,
    "fourth": 4,
    "fifth": 5,
    "sixth": 6,
    "seventh": 7,
    "eighth": 8,
    "ninth": 9,
    "tenth": 10,
}


@dataclass(frozen=True)
class CartIntent:
    kind: CartIntentKind
    request: AddCartItemRequest | None = None
    message: str | None = None


def normalize_text(value: str) -> str:
    return " ".join(value.split())


def clarification(message: str) -> CartIntent:
    return CartIntent(
        kind="clarification_required",
        message=message,
    )


def parse_reference_position(
    reference: str,
) -> int | None:
    text = normalize_text(reference).casefold()

    text = text.removeprefix("the ")

    ordinal = re.fullmatch(
        r"(first|second|third|fourth|fifth|"
        r"sixth|seventh|eighth|ninth|tenth)"
        r"(?:\s+(?:one|dish|option))?",
        text,
    )

    if ordinal is not None:
        return ORDINALS[ordinal.group(1)]

    numeric = re.fullmatch(
        r"(?:option|dish|#)\s*(\d{1,3})",
        text,
    )

    if numeric is not None:
        return int(numeric.group(1))

    return None


def resolve_recommendation(
    reference: str,
    context: ConversationContext,
    *,
    ordinal_order_verified: bool = False,
) -> tuple[RecentRecommendation | None, str | None]:
    """Resolve a reference using trusted recommendation data."""

    recommendations = context.recent_recommendations

    if not recommendations:
        return (
            None,
            "Search for eligible dishes before adding an item.",
        )

    position = parse_reference_position(reference)

    if position is not None:
        if not ordinal_order_verified:
            return (
                None,
                ("Please use the exact dish name or dish ID. "
                "The recommendation order is not verified."),
            )

        if not 1 <= position <= len(recommendations):
            return (
                None,
                "That option is not in the current recommendations.",
            )

        return recommendations[position - 1], None

    normalized = normalize_text(reference).casefold()

    matches = {
        recommendation.dish_id: recommendation
        for recommendation in recommendations
        if (
            recommendation.dish_id.casefold() == normalized
            or normalize_text(
                recommendation.name
            ).casefold() == normalized
        )
    }

    if len(matches) == 1:
        return next(iter(matches.values())), None

    if len(matches) > 1:
        dish_ids = ", ".join(
            sorted(matches)
        )

        return (
            None,
            ("Multiple matching dishes were found. "
            f"Specify one dish ID: {dish_ids}."),
        )

    return (
        None,
        ("Dish not found in the current recommendations. "
        "Please search for it or select a listed dish."),
    )


def parse_quantity(
    expression: str,
) -> tuple[int | None, str]:
    """Extract an explicitly supplied item quantity."""

    patterns = (
        (
            r"(?P<count>[+-]?\d+)\s+of\s+"
            r"(?P<reference>.+)"
        ),
        (
            r"(?P<count>[+-]?\d+)\s+"
            r"(?:x\s+)?(?P<reference>D\d{4})"
        ),
        (
            r"(?P<reference>D\d{4})\s+x\s*"
            r"(?P<count>[+-]?\d+)"
        ),
    )

    for pattern in patterns:
        match = re.fullmatch(
            pattern,
            expression,
            flags=re.IGNORECASE,
        )

        if match is None:
            continue

        raw_quantity = match.group("count")
        reference = match.group("reference")

        if len(raw_quantity) > 3:
            return None, reference

        quantity = int(raw_quantity)

        if not 1 <= quantity <= 99:
            return None, reference

        return quantity, reference

    return 1, expression


def resolve_cart_intent(
    message: str,
    context: ConversationContext,
    *,
    ordinal_order_verified: bool = False,
) -> CartIntent:
    """Resolve explicit cart instructions without executing them."""

    text = normalize_text(message)

    if not text:
        return CartIntent(kind="not_applicable")

    view_text = text.rstrip(".?!").strip()

    if re.fullmatch(
        r"(?:please\s+)?"
        r"(?:show|view|display)(?:\s+me)?"
        r"(?:\s+(?:my|the))?\s+cart",
        view_text,
        flags=re.IGNORECASE,
    ) or re.fullmatch(
        r"(?:what's|what is)\s+in\s+"
        r"(?:my|the)\s+cart",
        view_text,
        flags=re.IGNORECASE,
    ):
        return CartIntent(kind="view_cart")

    if not re.match(
        r"^(?:please\s+)?add\b",
        text,
        flags=re.IGNORECASE,
    ):
        return CartIntent(kind="not_applicable")

    if context.needs_clarification:
        return clarification(
            "Resolve your outstanding safety requirements "
            "before modifying the cart."
        )

    # Questions must not be interpreted as executable commands.
    if text.endswith("?"):
        return clarification(
            "Please explicitly specify the dish "
            "you want to add."
        )

    command = re.fullmatch(
        r"(?:please\s+)?add\s+"
        r"(?P<selection>.+?)"
        r"(?:\s+to\s+(?:my\s+|the\s+)?cart)?",
        text.rstrip(".").strip(),
        flags=re.IGNORECASE,
    )

    if command is None:
        return clarification(
            "Specify a dish name or dish ID to add."
        )

    quantity, reference = parse_quantity(
        command.group("selection")
    )

    if quantity is None:
        return clarification(
            "Quantity must be between 1 and 99."
        )

    recommendation, error = resolve_recommendation(
        reference,
        context,
        ordinal_order_verified=ordinal_order_verified,
    )

    if recommendation is None:
        return clarification(
            error or "Please select a valid dish."
        )

    restrictions = context.restrictions

    request = AddCartItemRequest(
        dish_id=recommendation.dish_id,
        quantity=quantity,
        diet=restrictions.diet,
        exclude_allergens=list(
            restrictions.exclude_allergens
        ),
        max_total=restrictions.max_total,
    )

    return CartIntent(
        kind="add_to_cart",
        request=request,
    )