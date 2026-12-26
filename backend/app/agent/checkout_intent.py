import re
from typing import Literal

CheckoutIntent = Literal[
    "not_applicable",
    "preview_order",
    "approval_status",
    "confirm_order",
    "place_order",
]


PREVIEW_COMMANDS = frozenset(
    {
        "checkout",
        "preview order",
        "preview my order",
        "proceed to checkout",
        "show checkout",
        "show my checkout",
        "show order summary",
        "review my order",
        "review order",
    }
)


APPROVAL_COMMANDS = frozenset(
    {
        "confirm order",
        "confirm my order",
        "approve order",
        "approve my order",
        "check approval status",
        "have i approved my order",
    }
)


PLACE_COMMANDS = frozenset(
    {
        "place order",
        "place my order",
        "place the order",
        "place this order",
        "place my approved order",
        "submit my order",
    }
)


PENDING_APPROVAL_COMMANDS = frozenset(
    {
        "yes",
        "confirm",
        "yes, confirm",
        "i approve",
    }
)


def resolve_checkout_intent(
    message: str,
    *,
    has_pending_confirmation: bool = False,
) -> CheckoutIntent:
    """Recognize explicit checkout commands without LLM authorization."""

    normalized = re.sub(
        r"\s+",
        " ",
        message.strip().casefold(),
    )

    normalized = normalized.rstrip(".!").strip()

    if normalized.startswith("please "):
        normalized = normalized.removeprefix(
            "please "
        )

    if normalized.endswith(" please"):
        normalized = normalized.removesuffix(
            " please"
        )

    # Only affirmative consent to a pending preview
    # can authorize chat-based ordering.
    if (
        has_pending_confirmation
        and normalized == "yes"
    ):
        return "confirm_order"

    # Placement must be an explicit command,
    # not a question.
    if normalized in PLACE_COMMANDS:
        return "place_order"

    # Preview and approval status are safe to
    # recognize as questions.
    read_command = normalized.rstrip("?").strip()

    if read_command in PREVIEW_COMMANDS:
        return "preview_order"

    if read_command in APPROVAL_COMMANDS:
        return "approval_status"

    if (
        has_pending_confirmation
        and read_command in PENDING_APPROVAL_COMMANDS
    ):
        return "approval_status"

    return "not_applicable"