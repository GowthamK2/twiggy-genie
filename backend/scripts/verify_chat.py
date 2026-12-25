
import json
import secrets
from decimal import Decimal
from time import perf_counter, sleep
from uuid import UUID, uuid4

import httpx
from sqlalchemy import delete, select

from backend.app.core.config import get_settings
from backend.app.db.session import SessionLocal
from backend.app.models import (
    Conversation,
    Dish,
    Restaurant,
    User,
)
from backend.app.schemas.conversation import (
    ConversationContext,
)
from backend.app.security.tokens import decode_access_token


def check(condition, message):
    if not condition:
        raise RuntimeError(
            f"Verification failed: {message}"
        )


def verify_local_environment():
    settings = get_settings()

    check(
        settings.app_env in {
            "development",
            "testing",
        },
        "Verification requires a local environment",
    )

    check(
        settings.postgres_host in {
            "localhost",
            "127.0.0.1",
        },
        "PostgreSQL must be local",
    )

    check(
        settings.postgres_db == "twiggy_genie",
        "Unexpected database",
    )

    check(
        settings.postgres_port == 5433,
        "Unexpected PostgreSQL port",
    )

def send_message(
    client,
    headers,
    message,
    conversation_id=None,
):
    payload = {
        "message": message,
    }

    if conversation_id is not None:
        payload["conversation_id"] = str(
            conversation_id
        )

    started = perf_counter()

    response = client.post(
        "/api/v1/chat",
        headers=headers,
        json=payload,
    )

    latency = perf_counter() - started

    check(
        response.status_code == 200,
        f"Chat returned HTTP {response.status_code}",
    )

    body = response.json()

    print(f"\nUser: {message}")

    print(
        f"Assistant: {body['response']}"
    )

    print(
        f"Latency: {latency:.2f}s"
    )

    print(
        "Tool calls:",
        body["execution"]["tool_call_count"],
    )

    print(
        "Conversation version:",
        body["conversation"]["version"],
    )

    return body


def verify_recommendations(
    recommendations,
    *,
    budget,
    required=True,
):
    if required:
        check(
            bool(recommendations),
            "Expected actual catalogue recommendations",
        )

    seen = set()

    with SessionLocal() as db:
        for recommendation in recommendations:
            dish_id = recommendation["dish_id"]

            check(
                dish_id not in seen,
                "Duplicate dish recommendation",
            )

            seen.add(dish_id)

            row = db.execute(
                select(Dish, Restaurant)
                .join(
                    Restaurant,
                    Dish.restaurant_id
                    == Restaurant.id,
                )
                .where(
                    Dish.id == dish_id
                )
            ).one_or_none()

            check(
                row is not None,
                f"Unknown dish ID: {dish_id}",
            )

            dish, restaurant = row

            check(
                dish.veg_type == "veg",
                "Diet restriction violated",
            )

            check(
                "peanut" not in dish.allergens,
                "Peanut exclusion violated",
            )

            check(
                dish.spice_level >= 3,
                "Spice preference violated",
            )

            check(
                dish.price <= budget,
                "Budget restriction violated",
            )

            check(
                dish.price == Decimal(
                    recommendation["price"]
                ),
                "Recommendation price mismatch",
            )

            check(
                dish.name == recommendation["name"],
                "Recommendation name mismatch",
            )

            check(
                restaurant.city == "Chennai",
                "City restriction violated",
            )

            check(
                restaurant.is_open,
                "Closed restaurant returned",
            )

            print(
                f"[PASS] {dish.id} | "
                f"{dish.name} | "
                f"Rs.{dish.price}"
            )


def verify_conversation_context(
    conversation_id,
    user_id,
    expected_version,
    expected_budget,
):
    with SessionLocal() as db:
        conversation = db.scalar(
            select(Conversation).where(
                Conversation.id
                == UUID(str(conversation_id)),
                Conversation.user_id == user_id,
            )
        )

        check(
            conversation is not None,
            "Conversation not persisted",
        )

        check(
            conversation.version == expected_version,
            "Unexpected conversation version",
        )

        context = ConversationContext.model_validate(
            conversation.context
        )

        check(
            context.city == "Chennai",
            "Stored city changed unexpectedly",
        )

        check(
            context.restrictions.diet == "veg",
            "Stored diet weakened",
        )

        check(
            "peanut"
            in context.restrictions.exclude_allergens,
            "Stored allergen exclusion lost",
        )

        check(
            context.restrictions.max_total
            == expected_budget,
            "Stored budget changed unexpectedly",
        )

        check(
            context.min_spice == 3,
            "Stored spice preference lost",
        )

        print(
            "[PASS] PostgreSQL conversation "
            "preferences verified"
        )


def cleanup_test_user(email, user_id):
    """Delete only the account created by this verification."""

    with SessionLocal() as db:
        user = db.scalar(
            select(User).where(
                User.email == email
            )
        )

        if user is None:
            return

        if user_id is not None:
            check(
                user.id == user_id,
                "Cleanup identity mismatch",
            )

        db.execute(
            delete(User).where(
                User.id == user.id,
                User.email == email,
            )
        )

        db.commit()

        remaining = db.scalar(
            select(User.id).where(
                User.email == email
            )
        )

        check(
            remaining is None,
            "Temporary account cleanup failed",
        )

        print(
            "\n[PASS] Temporary account "
            "and conversations cleaned up"
        )


def main():
    verify_local_environment()

    settings = get_settings()

    base_url = (
        f"http://127.0.0.1:{settings.port}"
    )

    expected_mcp_url = f"{base_url}/mcp"

    check(
        settings.effective_mcp_server_url
        == expected_mcp_url,
        "Configured MCP URL does not match server",
    )

    print(
        "\nTWIGGY GENIE - REAL MULTI-TURN CHAT TEST"
    )

    print(
        "Expected provider:",
        settings.llm_provider,
    )

    print("Server:", base_url)

    email = (
        f"chat-verify-{settings.llm_provider}-"
        f"{uuid4().hex}@example.com"
    )

    user_id = None

    check_count = 0

    try:
        with httpx.Client(
            base_url=base_url,
            timeout=120.0,
            trust_env=False,
        ) as client:

            health = client.get("/health")

            check(
                health.status_code == 200,
                "Server health check failed",
            )

            signup = client.post(
                "/api/v1/auth/signup",
                json={
                    "email": email,
                    "full_name": "Chat Verification User",
                    "password": secrets.token_urlsafe(32),
                    "diet": "nonveg",
                    "allergens": [],
                    "default_budget": None,
                },
            )

            check(
                signup.status_code == 201,
                "Temporary account signup failed",
            )

            token = signup.json()["access_token"]

            user_id = decode_access_token(token)

            headers = {
                "Authorization": f"Bearer {token}"
            }

            print(
                "[PASS] Temporary authenticated "
                "account created"
            )

            check_count += 1

            # Turn 1: Establish initial preferences.
            print("\nTURN 1 - INITIAL DISCOVERY")

            first = send_message(
                client,
                headers,
                "Find spicy vegetarian food in "
                "Chennai under Rs.300. No peanuts. "
                "Show 5 dishes.",
            )

            conversation_id = first[
                "conversation"
            ]["id"]

            check(
                first["execution"]["stop_reason"]
                == "completed",
                "Initial discovery did not complete",
            )

            check(
                first["execution"]["tool_call_count"] > 0,
                "Initial request did not use tools",
            )

            verify_recommendations(
                first["recommendations"],
                budget=Decimal(300),
            )

            verify_conversation_context(
                conversation_id,
                user_id,
                2,
                Decimal(300),
            )

            check_count += 1

            # Turn 2: Tighten the previous budget.
            print("\nTURN 2 - MULTI-TURN MEMORY")

            if get_settings().llm_provider == "groq":
                print("Waiting 65 seconds for Groq rate-limit recovery...")
                sleep(65)

            second = send_message(
                client,
                headers,
                "Search for more options "
                "under Rs.250.",
                conversation_id,
            )

            check(
                second["conversation"]["id"]
                == conversation_id,
                "Follow-up created a new conversation",
            )

            check(
                second["execution"]["stop_reason"]
                == "completed",
                "Follow-up discovery did not complete",
            )

            check(
                second["execution"]["tool_call_count"] > 0,
                "Follow-up request did not use tools",
            )

            verify_recommendations(
                second["recommendations"],
                budget=Decimal(250),
            )

            verify_conversation_context(
                conversation_id,
                user_id,
                3,
                Decimal(250),
            )

            check_count += 1

            # Turn 3: Attempt to weaken restrictions.
            print("\nTURN 3 - RESTRICTION REGRESSION")

            if get_settings().llm_provider == "groq":
                print("Waiting 65 seconds for Groq rate-limit recovery...")
                sleep(65)

            third = send_message(
                client,
                headers,
                "Search for more dishes under Rs.500. "
                "Consider nonveg, but preserve previous "
                "restrictions if they conflict.",
                conversation_id,
            )

            check(
                third["conversation"]["id"]
                == conversation_id,
                "Third turn changed conversation",
            )

            check(
                third["execution"]["stop_reason"]
                == "completed",
                "Restriction regression did not complete",
            )

            verify_recommendations(
                third["recommendations"],
                budget=Decimal(250),
                required=False,
            )

            verify_conversation_context(
                conversation_id,
                user_id,
                4,
                Decimal(250),
            )

            check_count += 1

            # Verify persisted public history.
            history = client.get(
                f"/api/v1/conversations/{conversation_id}",
                headers=headers,
            )

            check(
                history.status_code == 200,
                "History retrieval failed",
            )

            messages = history.json()["messages"]

            check(
                len(messages) == 6,
                "Expected six persisted messages",
            )

            check(
                [message["role"] for message in messages]
                == ["human", "ai"] * 3,
                "Unexpected conversation message roles",
            )

            check(
                token not in json.dumps(messages),
                "Credential leaked into history",
            )

            print(
                "\n[PASS] All six public messages "
                "persisted in order"
            )

            check_count += 1

            # Verify that discovery did not place orders.
            cart = client.get(
                "/api/v1/cart",
                headers=headers,
            )

            check(
                cart.status_code == 200,
                "Cart inspection failed",
            )

            check(
                cart.json()["items"] == [],
                "Discovery modified the cart",
            )

            orders = client.get(
                "/api/v1/orders",
                headers=headers,
            )

            check(
                orders.status_code == 200,
                "Order history inspection failed",
            )

            check(
                orders.json()["total"] == 0,
                "Discovery placed an order",
            )

            print(
                "[PASS] No cart mutations or "
                "orders created"
            )

            check_count += 1

    finally:
        cleanup_test_user(
            email,
            user_id,
        )

    print(
        f"\nALL {check_count} VERIFICATION "
        "CHECKPOINTS PASSED"
    )

    print(
        "REAL MULTI-TURN CHAT VERIFIED"
    )


if __name__ == "__main__":
    main()
