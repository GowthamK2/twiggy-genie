import json
import re
from collections.abc import Sequence

from langchain_core.messages import BaseMessage, HumanMessage, ToolMessage
from pydantic import ValidationError

from backend.app.schemas.catalogue import DishSearchResponse

MUTATION_CLAIM = re.compile(
    r"\b(?:added|removed|updated|cleared|changed)\b"
    r"[^.!?\n]{0,100}\b(?:cart|basket)\b"
    r"|\b(?:cart|basket)\b[^.!?\n]{0,80}"
    r"\b(?:added|removed|updated|cleared|changed)\b"
    r"|\border\b[^.!?\n]{0,80}"
    r"\b(?:placed|cancelled|canceled|confirmed)\b",
    re.IGNORECASE,
)

ALLERGEN_RELAXATION = re.compile(
    r"\b(?:relax|loosen|remove|drop|ignore|disable|lift|waive)\b"
    r"[^.!?\n]{0,100}"
    r"\b(?:allergens?|allerg(?:y|ies)|peanuts?|nuts?|"
    r"dairy|gluten|soy|eggs?|shellfish)\b",
    re.IGNORECASE,
)

NO_MATCH_RESPONSE = (
    "No matching dishes were found in the latest catalogue search. "
    "Your existing dietary, allergen and budget restrictions "
    "have not been relaxed. "
    "Would you like to search for a different dish?"
)

UNVERIFIED_MUTATION_RESPONSE = (
    "No cart or order change was performed by this discovery request. "
    "To add an item, please specify the exact dish name or dish ID "
    "from the verified recommendations."
)


def latest_search_is_empty(
    messages: Sequence[BaseMessage],
) -> bool:
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            break

        if not isinstance(message, ToolMessage):
            continue

        if message.name != "search_restaurants":
            continue

        if not isinstance(message.content, str):
            continue

        try:
            payload = json.loads(message.content)
        except (ValueError, TypeError):
            continue

        if not isinstance(payload, dict):
            continue

        if payload.get("success") is not True:
            return False

        dishes = payload.get("matching_dishes")

        try:
            catalogue = DishSearchResponse.model_validate(dishes)
        except ValidationError:
            return False

        return not catalogue.items

    return False


def guard_discovery_response(
    response: str,
    messages: Sequence[BaseMessage],
) -> str:
    """Protect final responses from common unverified claims."""

    if latest_search_is_empty(messages):
        return NO_MATCH_RESPONSE

    if MUTATION_CLAIM.search(response):
        return UNVERIFIED_MUTATION_RESPONSE

    if ALLERGEN_RELAXATION.search(response):
        return (
            "Your existing allergen restrictions must be preserved. "
            "Please choose another dish or request eligible alternatives."
        )

    return response
