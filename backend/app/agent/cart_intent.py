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
    "update_quantity",
    "swap_less_spicy",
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
    reference: str | None = None
    quantity: int | None = None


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

    def normalize_dish_name(value: str) -> str:
        value = value.replace("(", " ").replace(")", " ")
        return normalize_text(value).casefold()

    normalized = normalize_dish_name(reference)

    matches = {
        recommendation.dish_id: recommendation
        for recommendation in recommendations
        if (
            recommendation.dish_id.casefold() == normalized
            or normalize_dish_name(
                recommendation.name
            ) == normalized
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



def normalize_hinglish_cart_command(text: str) -> str:
    if re.search(
        r"\b(?:nahi|nahin|mat)\b",
        text,
        re.IGNORECASE,
    ):
        return text

    if re.fullmatch(
        r"(?:mera\s+)?cart\s+(?:dikhao|dikao|dikhaiye|dikaiye|dekhao)[.!]?",
        text,
        re.IGNORECASE,
    ):
        return "view cart"

    match = re.fullmatch(
        r"(?P<reference>.+?)\s+(?:ko\s+)?"
        r"(?:mere\s+)?cart\s+(?:mein|me|mai)\s+"
        r"(?:daalo|dalo|add\s+karo)[.!]?",
        text,
        re.IGNORECASE,
    )

    if match is None:
        match = re.fullmatch(
            r"(?P<reference>D\d{4})\s+add\s+karo[.!]?",
            text,
            re.IGNORECASE,
        )

    if match is None:
        return text

    reference = match.group("reference")

    reference = re.sub(
        r"^pehl[ai](?:\s+(?:option|dish|one))?$",
        "first option",
        reference,
        flags=re.IGNORECASE,
    )

    return f"add {reference} to my cart"


def resolve_cart_intent(
    message: str,
    context: ConversationContext,
    *,
    ordinal_order_verified: bool = False,
) -> CartIntent:
    """Resolve explicit cart instructions without executing them."""

    text = normalize_hinglish_cart_command(normalize_text(message))

    # Voice transcripts may include an affirmative prefix.
    # This does not constitute checkout approval.
    text = re.sub(
        r"^yes[,\s.!]+(?=(?:please\s+)?add\b)",
        "",
        text,
        count=1,
        flags=re.IGNORECASE,
    )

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

    if re.match(
        r"^(?:please\s+)?(?:make|set|change|swap|replace)\b",
        text,
        flags=re.IGNORECASE,
    ):
        if context.needs_clarification:
            return clarification(
                "Resolve your safety requirements before editing the cart."
            )

        if text.endswith("?"):
            return clarification(
                "Please explicitly confirm the cart edit."
            )

        edit_text = text.rstrip(".!").strip()

        quantity_match = re.fullmatch(
            r"(?:please\s+)?(?:make|set|change)\s+"
            r"(?P<reference>.+?)\s+(?:to\s+)?"
            r"(?P<count>[+-]?\d{1,3}|one|two|three|four|"
            r"five|six|seven|eight|nine|ten)",
            edit_text,
            flags=re.IGNORECASE,
        )

        if quantity_match is not None:
            words = {
                "one": 1,
                "two": 2,
                "three": 3,
                "four": 4,
                "five": 5,
                "six": 6,
                "seven": 7,
                "eight": 8,
                "nine": 9,
                "ten": 10,
            }

            raw = quantity_match.group("count").casefold()

            quantity = (
                words[raw]
                if raw in words
                else int(raw)
            )

            if not 1 <= quantity <= 99:
                return clarification(
                    "Quantity must be between 1 and 99."
                )

            return CartIntent(
                kind="update_quantity",
                reference=quantity_match.group("reference"),
                quantity=quantity,
            )

        swap_match = re.fullmatch(
            r"(?:please\s+)?(?:swap|replace)\s+"
            r"(?P<reference>.+?)\s+(?:for|with)\s+"
            r"(?:something\s+|a\s+)?less\s+spicy"
            r"(?:\s+(?:dish|option))?",
            edit_text,
            flags=re.IGNORECASE,
        )

        if swap_match is not None:
            return CartIntent(
                kind="swap_less_spicy",
                reference=swap_match.group("reference"),
            )

        return clarification(
            "Which dish and quantity would you like to change?"
        )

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