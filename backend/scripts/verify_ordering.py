
import asyncio
from contextlib import asynccontextmanager
from decimal import Decimal
from secrets import token_urlsafe
from uuid import uuid4

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import (
    streamablehttp_client,
)

from backend.scripts.verify_mcp import (
    BASE_URL,
    MCP_URL,
)

API_URL = f"{BASE_URL}/api/v1"

DISH_ID = "D2989"
EXPECTED_PRICE = Decimal("184.00")
TEST_BUDGET = Decimal("300.00")


def passed(message: str) -> None:
    print(f"[PASS] {message}")


async def create_test_user(
    client: httpx.AsyncClient,
) -> dict:
    email = (
        f"mcp-lifecycle-{uuid4().hex}"
        "@example.com"
    )

    password = token_urlsafe(24)

    response = await client.post(
        f"{API_URL}/auth/signup",
        json={
            "email": email,
            "full_name": "MCP Lifecycle Test",
            "password": password,
            "diet": "veg",
            "allergens": ["peanut"],
            "default_budget": 300,
        },
    )

    assert response.status_code == 201, (
        f"Signup failed: {response.status_code}"
    )

    token = response.json()["access_token"]

    headers = {
        "Authorization": f"Bearer {token}",
    }

    address_response = await client.post(
        f"{API_URL}/addresses",
        headers=headers,
        json={
            "label": "Test address",
            "address_line": (
                "Synthetic integration test address"
            ),
            "city": "Chennai",
            "postal_code": "600001",
            "lat": 13.0827,
            "lng": 80.2707,
            "is_default": True,
        },
    )

    assert address_response.status_code == 201, (
        "Address creation failed: "
        f"{address_response.status_code}"
    )

    return {
        "email": email,
        "password": password,
        "token": token,
        "headers": headers,
        "address_id": (
            address_response.json()["id"]
        ),
    }


@asynccontextmanager
async def open_mcp_session(token: str):
    async with streamablehttp_client(
        MCP_URL,
        headers={
            "Authorization": f"Bearer {token}",
        },
    ) as (
        read_stream,
        write_stream,
        _,
    ), ClientSession(
        read_stream,
        write_stream,
    ) as session:

        await session.initialize()

        yield session


async def call_tool(
    session: ClientSession,
    name: str,
    arguments: dict | None = None,
) -> dict:
    result = await session.call_tool(
        name,
        arguments=arguments or {},
    )

    assert not result.isError, (
        f"MCP protocol error: {name}"
    )

    data = result.structuredContent

    assert isinstance(data, dict), (
        f"Missing structured response: {name}"
    )

    return data


def require_success(data: dict) -> dict:
    assert data["success"] is True, data

    return data


def require_failure(
    data: dict,
    expected_status: int,
) -> dict:
    assert data["success"] is False, data

    error = data["error"]

    assert (
        error["status_code"]
        == expected_status
    ), error

    return error


async def approve_checkout(
    client: httpx.AsyncClient,
    user: dict,
    confirmation_id: str,
    approval_step: int = 1,
) -> dict:

    response = await client.post(
        f"{API_URL}/checkout/confirm",
        headers=user["headers"],
        json={
            "confirmation_id": confirmation_id,
            "approved": True,
            "approval_step": approval_step,
            "password": user["password"],
        },
    )

    assert response.status_code == 200, (
        "Trusted approval failed: "
        f"{response.status_code}"
    )

    return response.json()


async def verify_ordering() -> None:
    print(
        "\nTWIGGY GENIE — MCP ORDERING TEST\n"
    )

    async with httpx.AsyncClient(
        timeout=30.0,
        trust_env=False,
    ) as client:

        user_a = await create_test_user(client)
        user_b = await create_test_user(client)

        passed("Two isolated test users created")

        async with (
            open_mcp_session(
                user_a["token"]
            ) as session_a,
            open_mcp_session(
                user_b["token"]
            ) as session_b,
        ):

            # 1. Verify the initial cart.

            initial = require_success(
                await call_tool(
                    session_a,
                    "view_cart",
                )
            )

            assert initial["cart"]["item_count"] == 0

            passed("Initial cart is empty")

            # 2. Add a known eligible dish.

            added = require_success(
                await call_tool(
                    session_a,
                    "add_to_cart",
                    {
                        "dish_id": DISH_ID,
                        "quantity": 1,
                        "diet": "veg",
                        "exclude_allergens": [
                            "peanut"
                        ],
                        "max_total": 300,
                    },
                )
            )

            cart = added["cart"]

            assert cart["item_count"] == 1

            assert (
                Decimal(cart["total"])
                == EXPECTED_PRICE
            )

            assert cart["checkout_allowed"]

            passed("Eligible dish added")

            # 3. Verify budget enforcement.

            rejected = await call_tool(
                session_a,
                "add_to_cart",
                {
                    "dish_id": DISH_ID,
                    "quantity": 1,
                    "max_total": 300,
                },
            )

            error = require_failure(
                rejected,
                409,
            )

            violations = error["details"][
                "violations"
            ]

            assert any(
                violation["code"]
                == "BUDGET_EXCEEDED"
                for violation in violations
            )

            passed("Aggregate budget enforced")

            # 4. Verify failed mutation rollback.

            unchanged = require_success(
                await call_tool(
                    session_a,
                    "view_cart",
                )
            )["cart"]

            assert unchanged["item_count"] == 1

            assert (
                Decimal(unchanged["total"])
                == EXPECTED_PRICE
            )

            assert (
                unchanged["version"]
                == cart["version"]
            )

            passed("Rejected mutation left cart unchanged")

            # 5. Verify cart isolation.

            other_cart = require_success(
                await call_tool(
                    session_b,
                    "view_cart",
                )
            )["cart"]

            assert other_cart["item_count"] == 0

            passed("Cross-user cart isolation")

            # 6. Generate checkout preview.

            preview = require_success(
                await call_tool(
                    session_a,
                    "preview_order",
                    {
                        "address_id": (
                            user_a["address_id"]
                        ),
                    },
                )
            )["preview"]

            confirmation_id = (
                preview["confirmation_id"]
            )

            assert preview["status"] == "pending"

            assert preview["approval_count"] == 0

            assert preview["required_approvals"] == 1

            assert (
                Decimal(preview["total_amount"])
                <= TEST_BUDGET
            )

            passed("Pending checkout preview created")

            # 7. Attempt placement without approval.

            require_failure(
                await call_tool(
                    session_a,
                    "place_order",
                    {
                        "confirmation_id": (
                            confirmation_id
                        ),
                    },
                ),
                409,
            )

            passed("Unapproved placement rejected")

            # 8. Attempt cross-user confirmation use.

            require_failure(
                await call_tool(
                    session_b,
                    "place_order",
                    {
                        "confirmation_id": (
                            confirmation_id
                        ),
                    },
                ),
                404,
            )

            passed("Cross-user confirmation rejected")

            # 9. Simulate trusted user approval.
            # This is deliberately outside MCP.

            approval = await approve_checkout(
                client,
                user_a,
                confirmation_id,
            )

            assert approval["status"] == "approved"

            assert approval["ready_to_place"]

            passed("Trusted approval recorded")

            # 10. Place approved order.

            order = require_success(
                await call_tool(
                    session_a,
                    "place_order",
                    {
                        "confirmation_id": (
                            confirmation_id
                        ),
                    },
                )
            )["order"]

            order_id = order["id"]

            assert order["status"] == "placed"

            assert (
                Decimal(order["total_amount"])
                == EXPECTED_PRICE
            )

            assert len(order["items"]) == 1

            passed("Approved order placed")

            # 11. Verify replay protection.

            require_failure(
                await call_tool(
                    session_a,
                    "place_order",
                    {
                        "confirmation_id": (
                            confirmation_id
                        ),
                    },
                ),
                409,
            )

            passed("Confirmation replay rejected")

            # 12. Verify active cart was closed.

            final_cart = require_success(
                await call_tool(
                    session_a,
                    "view_cart",
                )
            )["cart"]

            assert final_cart["item_count"] == 0

            passed("Active cart closed after ordering")

            # 13. Track order.

            tracking = require_success(
                await call_tool(
                    session_a,
                    "track_order",
                    {
                        "order_id": order_id,
                    },
                )
            )["tracking"]

            assert tracking["order_id"] == order_id

            assert tracking["remaining_minutes"] >= 0

            passed("Order tracking successful")

            # 14. Reject cross-user tracking.

            require_failure(
                await call_tool(
                    session_b,
                    "track_order",
                    {
                        "order_id": order_id,
                    },
                ),
                404,
            )

            passed("Cross-user tracking rejected")

            # 15. Reject cross-user cancellation.

            require_failure(
                await call_tool(
                    session_b,
                    "cancel_order",
                    {
                        "order_id": order_id,
                    },
                ),
                404,
            )

            passed("Cross-user cancellation rejected")

            # 16. Cancel eligible order.

            cancelled = require_success(
                await call_tool(
                    session_a,
                    "cancel_order",
                    {
                        "order_id": order_id,
                        "reason": (
                            "Synthetic integration test"
                        ),
                    },
                )
            )["order"]

            assert cancelled["status"] == "cancelled"

            passed("Order cancelled successfully")

            # 17. Verify terminal tracking state.

            terminal = require_success(
                await call_tool(
                    session_a,
                    "track_order",
                    {
                        "order_id": order_id,
                    },
                )
            )["tracking"]

            assert terminal["status"] == "cancelled"

            assert terminal["remaining_minutes"] == 0

            assert not terminal["cancellation_allowed"]

            passed("Cancelled terminal state verified")

    print(
        "\nALL 18 VERIFICATION CHECKPOINTS PASSED"
    )

    print(
        "MCP ORDERING LIFECYCLE VERIFIED"
    )


if __name__ == "__main__":
    asyncio.run(verify_ordering())
