
import asyncio
from decimal import Decimal

import httpx

from backend.scripts.verify_ordering import (
    API_URL,
    DISH_ID,
    approve_checkout,
    call_tool,
    create_test_user,
    open_mcp_session,
    passed,
    require_failure,
    require_success,
)


async def verify_security() -> None:
    print(
        "\nTWIGGY GENIE — MCP SECURITY TEST\n"
    )

    async with httpx.AsyncClient(
        timeout=30.0,
        trust_env=False,
    ) as client:

        user_a = await create_test_user(client)
        user_b = await create_test_user(client)

        passed("Independent test identities created")

        async with (
            open_mcp_session(
                user_a["token"]
            ) as session_a,
            open_mcp_session(
                user_b["token"]
            ) as session_b,
        ):

            # Test 1: Concurrent cart mutations.

            result_a, result_b = await asyncio.gather(
                call_tool(
                    session_a,
                    "add_to_cart",
                    {
                        "dish_id": DISH_ID,
                        "quantity": 1,
                        "max_total": 300,
                    },
                ),
                call_tool(
                    session_b,
                    "view_cart",
                ),
            )

            cart_a = require_success(
                result_a
            )["cart"]

            cart_b = require_success(
                result_b
            )["cart"]

            assert cart_a["item_count"] == 1
            assert cart_b["item_count"] == 0

            passed(
                "Concurrent mutation and read "
                "preserved user isolation"
            )

            # Test 2: Repeated concurrent reads.

            for _ in range(10):
                result_a, result_b = (
                    await asyncio.gather(
                        call_tool(
                            session_a,
                            "view_cart",
                        ),
                        call_tool(
                            session_b,
                            "view_cart",
                        ),
                    )
                )

                assert require_success(
                    result_a
                )["cart"]["item_count"] == 1

                assert require_success(
                    result_b
                )["cart"]["item_count"] == 0

            passed(
                "Ten concurrent identity "
                "isolation rounds passed"
            )

            # Test 3: Cross-user delivery address.

            require_failure(
                await call_tool(
                    session_a,
                    "preview_order",
                    {
                        "address_id": (
                            user_b["address_id"]
                        ),
                    },
                ),
                404,
            )

            passed(
                "Cross-user address rejected"
            )

            # Test 4: Cart policy persistence.

            require_failure(
                await call_tool(
                    session_a,
                    "add_to_cart",
                    {
                        "dish_id": DISH_ID,
                        "quantity": 1,
                        "max_total": 1000,
                    },
                ),
                409,
            )

            passed(
                "Existing cart budget cannot "
                "be weakened"
            )

            # Test 5: Prepare a high-value cart.
            # User B has no active cart restrictions.

            response = await client.patch(
                f"{API_URL}/users/me",
                headers=user_b["headers"],
                json={
                    "default_budget": 5000,
                },
            )

            assert response.status_code == 200

            high_cart = require_success(
                await call_tool(
                    session_b,
                    "add_to_cart",
                    {
                        "dish_id": DISH_ID,
                        "quantity": 12,
                        "max_total": 5000,
                    },
                )
            )["cart"]

            assert (
                Decimal(high_cart["total"])
                > Decimal(2000)
            )

            assert (
                high_cart["required_approvals"]
                == 2
            )

            passed(
                "High-value cart requires "
                "two approvals"
            )

            preview = require_success(
                await call_tool(
                    session_b,
                    "preview_order",
                )
            )["preview"]

            confirmation_id = (
                preview["confirmation_id"]
            )

            assert (
                preview["required_approvals"]
                == 2
            )

            assert preview["approval_count"] == 0

            passed(
                "High-value preview created"
            )

            # Test 6: First approval is insufficient.

            approval = await approve_checkout(
                client,
                user_b,
                confirmation_id,
                approval_step=1,
            )

            assert approval["approval_count"] == 1

            assert not approval["ready_to_place"]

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
                409,
            )

            passed(
                "Placement after only one "
                "approval rejected"
            )

            # Test 7: Repeating approval step 1.

            repeated = await client.post(
                f"{API_URL}/checkout/confirm",
                headers=user_b["headers"],
                json={
                    "confirmation_id": (
                        confirmation_id
                    ),
                    "approved": True,
                    "approval_step": 1,
                    "password": (
                        user_b["password"]
                    ),
                },
            )

            assert repeated.status_code == 409

            passed(
                "Repeated approval step rejected"
            )

            # Test 8: Second explicit approval.

            approval = await approve_checkout(
                client,
                user_b,
                confirmation_id,
                approval_step=2,
            )

            assert approval["approval_count"] == 2

            assert approval["ready_to_place"]

            passed(
                "Second approval authorized placement"
            )

            # Test 9: Approved high-value placement.

            order = require_success(
                await call_tool(
                    session_b,
                    "place_order",
                    {
                        "confirmation_id": (
                            confirmation_id
                        ),
                    },
                )
            )["order"]

            assert (
                Decimal(order["total_amount"])
                == Decimal(high_cart["total"])
            )

            passed(
                "High-value order placed only "
                "after both approvals"
            )

            # Cancel the synthetic test order.

            cancelled = require_success(
                await call_tool(
                    session_b,
                    "cancel_order",
                    {
                        "order_id": order["id"],
                        "reason": (
                            "Synthetic security test"
                        ),
                    },
                )
            )["order"]

            assert cancelled["status"] == "cancelled"

            passed("Synthetic order cancelled")

    print(
        "\nALL 12 SECURITY CHECKPOINTS PASSED"
    )

    print(
        "MCP SECURITY REGRESSION VERIFIED"
    )


if __name__ == "__main__":
    asyncio.run(verify_security())
