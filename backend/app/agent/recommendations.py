
import json
from collections.abc import Sequence

from langchain_core.messages import (
    BaseMessage,
    ToolMessage,
)
from pydantic import ValidationError

from backend.app.agent.message_codec import sanitize_text
from backend.app.schemas.conversation import RecentRecommendation

MAX_RECOMMENDATIONS = 20

DISCOVERY_RESULT_FIELDS = {
    "search_restaurants": "matching_dishes",
    "get_menu": "menu",
}


def extract_recent_recommendations(
    messages: Sequence[BaseMessage],
    *,
    secrets: tuple[str, ...] = (),
) -> list[RecentRecommendation] | None:
    """Project recommendations from the latest successful discovery."""

    for message in reversed(messages):
        if not isinstance(message, ToolMessage):
            continue

        field = DISCOVERY_RESULT_FIELDS.get(
            message.name
        )

        if field is None:
            continue

        if not isinstance(message.content, str):
            continue

        try:
            payload = json.loads(message.content)

        except json.JSONDecodeError:
            continue

        if not isinstance(payload, dict):
            continue

        if payload.get("success") is not True:
            continue

        catalogue = payload.get(field)

        if not isinstance(catalogue, dict):
            continue

        items = catalogue.get("items")

        if not isinstance(items, list):
            continue

        recommendations = []

        seen_ids: set[str] = set()

        for item in items:
            if not isinstance(item, dict):
                continue

            name = item.get("name")

            if not isinstance(name, str):
                continue

            try:
                recommendation = (
                    RecentRecommendation.model_validate(
                        {
                            "dish_id": item.get("id"),
                            "name": sanitize_text(
                                name,
                                secrets=secrets,
                            ),
                            "price": item.get("price"),
                        }
                    )
                )

            except ValidationError:
                continue

            if recommendation.dish_id in seen_ids:
                continue

            seen_ids.add(
                recommendation.dish_id
            )

            recommendations.append(
                recommendation
            )

            if (
                len(recommendations)
                >= MAX_RECOMMENDATIONS
            ):
                break

        return recommendations

    return None
