from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import GroupOrder, User
from backend.app.schemas.cart import AddCartItemRequest
from backend.app.schemas.group_order import (
    GroupItemResponse,
    GroupMemberResponse,
    GroupMergeResponse,
    GroupOrderResponse,
)
from backend.app.services.cart_service import (
    add_cart_item,
    build_cart_response,
    get_active_cart,
    lock_user,
)

MAX_MEMBERS = 10
MAX_MEMBER_ITEMS = 20
GROUP_TTL_HOURS = 24


class GroupOrderError(ValueError):
    def __init__(self, message: str, status_code: int = 409):
        super().__init__(message)
        self.status_code = status_code


def member_record(user: User) -> dict:
    return {
        "name": user.full_name,
        "selection": None,
    }


def load_group(
    db: Session,
    group_id: UUID,
    *,
    lock: bool = False,
) -> GroupOrder:
    statement = select(GroupOrder).where(
        GroupOrder.id == group_id
    )

    if lock:
        statement = (
            statement.with_for_update()
            .execution_options(populate_existing=True)
        )

    group = db.scalars(statement).one_or_none()

    if group is None:
        raise GroupOrderError("Group not found", 404)

    return group


def require_member(group: GroupOrder, user: User) -> None:
    if str(user.id) not in group.members:
        raise GroupOrderError("Group not found", 404)


def require_open(group: GroupOrder) -> None:
    if group.status != "open":
        raise GroupOrderError("Group is already merged")

    if group.expires_at <= datetime.now(UTC):
        raise GroupOrderError("This invitation has expired")


def is_ready(group: GroupOrder) -> bool:
    host_key = str(group.host_id)

    return (
        all(
            member["selection"] is not None
            for member in group.members.values()
        )
        and any(
            key != host_key
            and member["selection"]
            and member["selection"]["items"]
            for key, member in group.members.items()
        )
    )


def build_group_response(
    group: GroupOrder,
    user: User,
) -> GroupOrderResponse:
    host_key = str(group.host_id)
    user_key = str(user.id)

    members = []

    for key, record in sorted(
        group.members.items(),
        key=lambda pair: (
            pair[0] != host_key,
            pair[1]["name"],
            pair[0],
        ),
    ):
        selection = record["selection"]

        members.append(
            GroupMemberResponse(
                name=record["name"],
                is_host=(key == host_key),
                is_you=(key == user_key),
                shared=selection is not None,
                items=(
                    selection["items"]
                    if selection else []
                ),
                subtotal=(
                    Decimal(selection["subtotal"])
                    if selection else Decimal("0.00")
                ),
            )
        )

    status = group.status

    if (
        status == "open"
        and group.expires_at <= datetime.now(UTC)
    ):
        status = "expired"

    return GroupOrderResponse(
        group_id=group.id,
        city=group.city,
        status=status,
        version=group.version,
        expires_at=group.expires_at,
        is_host=user.id == group.host_id,
        members=members,
        total=sum(
            (member.subtotal for member in members),
            Decimal("0.00"),
        ),
        can_merge=(
            status == "open"
            and user.id == group.host_id
            and is_ready(group)
        ),
    )


def create_group(
    db: Session,
    user: User,
    city: str,
) -> GroupOrderResponse:
    group = GroupOrder(
        host_id=user.id,
        city=city,
        members={
            str(user.id): member_record(user),
        },
        expires_at=(
            datetime.now(UTC)
            + timedelta(hours=GROUP_TTL_HOURS)
        ),
    )

    db.add(group)
    db.flush()

    response = build_group_response(group, user)

    db.commit()
    return response


def join_group(
    db: Session,
    user: User,
    group_id: UUID,
) -> GroupOrderResponse:
    group = load_group(db, group_id, lock=True)
    key = str(user.id)

    if key not in group.members:
        require_open(group)

        if len(group.members) >= MAX_MEMBERS:
            raise GroupOrderError("Group is full")

        group.members = {
            **group.members,
            key: member_record(user),
        }
        group.version += 1

    response = build_group_response(group, user)

    db.commit()
    return response


def get_group(
    db: Session,
    user: User,
    group_id: UUID,
) -> GroupOrderResponse:
    group = load_group(db, group_id)
    require_member(group, user)

    return build_group_response(group, user)


def capture_selection(
    db: Session,
    user: User,
    city: str,
) -> dict:
    """Capture a fresh catalogue-validated cart snapshot."""

    cart = get_active_cart(
        db,
        user,
        lock=True,
    )

    response = build_cart_response(db, user, cart)

    if len(response.items) > MAX_MEMBER_ITEMS:
        raise GroupOrderError(
            "Too many distinct dishes in this selection"
        )

    if any(
        item.city != city
        for item in response.items
    ):
        raise GroupOrderError(
            "All selected dishes must match the group city"
        )

    if response.items and not response.checkout_allowed:
        raise GroupOrderError(
            "Cart must satisfy safety restrictions before sharing"
        )

    return {
        "cart_id": (
            str(response.cart_id)
            if response.cart_id else None
        ),
        "cart_version": response.version,
        "items": [
            GroupItemResponse.model_validate(
                item,
                from_attributes=True,
            ).model_dump(mode="json")
            for item in response.items
        ],
        "subtotal": str(response.subtotal),
    }


def share_selection(
    db: Session,
    user: User,
    group_id: UUID,
) -> GroupOrderResponse:
    group = load_group(db, group_id, lock=True)

    require_member(group, user)
    require_open(group)

    user = lock_user(db, user)

    selection = capture_selection(
        db,
        user,
        group.city,
    )

    key = str(user.id)

    record = {
        "name": user.full_name,
        "selection": selection,
    }

    if group.members[key] != record:
        group.members = {
            **group.members,
            key: record,
        }
        group.version += 1

    response = build_group_response(group, user)

    db.commit()
    return response


def merge_group(
    db: Session,
    user: User,
    group_id: UUID,
    expected_version: int,
) -> GroupMergeResponse:
    """Import guest selections atomically into the host cart."""

    group = load_group(db, group_id, lock=True)

    require_member(group, user)

    if group.host_id != user.id:
        raise GroupOrderError(
            "Only the host can merge this group",
            403,
        )

    require_open(group)

    if group.version != expected_version:
        raise GroupOrderError(
            "Group has changed. Refresh and review again"
        )

    if not is_ready(group):
        raise GroupOrderError(
            "All members must share their selections first"
        )

    # Lock member accounts in stable order before revalidation.
    locked_users = {}

    for key in sorted(group.members):
        member = db.get(User, UUID(key))

        if member is None or not member.is_active:
            raise GroupOrderError(
                "A group member is no longer available"
            )

        locked_users[key] = lock_user(db, member)

    guest_quantities = {}

    # Reject stale selections before making any cart changes.
    for key, record in group.members.items():
        try:
            current = capture_selection(
                db,
                locked_users[key],
                group.city,
            )
        except GroupOrderError as exc:
            raise GroupOrderError(
                "A member must update and share their cart again"
            ) from exc

        if current != record["selection"]:
            raise GroupOrderError(
                "A member changed their cart. Share again before merging"
            )

        # The host's own selection already exists in the host cart.
        if key == str(group.host_id):
            continue

        for item in current["items"]:
            dish_id = item["dish_id"]

            guest_quantities[dish_id] = (
                guest_quantities.get(dish_id, 0)
                + item["quantity"]
            )

    host = locked_users[str(group.host_id)]
    cart_response = None

    for dish_id, quantity in sorted(
        guest_quantities.items()
    ):
        if quantity > 99:
            raise GroupOrderError(
                "Group quantity exceeds the permitted maximum"
            )

        # Use the existing trusted cart executor.
        # Commit only after every selection succeeds.
        cart_response = add_cart_item(
            db,
            host,
            AddCartItemRequest(
                dish_id=dish_id,
                quantity=quantity,
            ),
            commit=False,
        )

    if cart_response is None:
        raise GroupOrderError("No guest selections to merge")

    group.status = "merged"
    group.version += 1

    db.flush()

    response = GroupMergeResponse(
        group=build_group_response(group, host),
        cart=cart_response,
    )

    db.commit()
    return response
