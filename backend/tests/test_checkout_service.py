
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest

from backend.app.services.checkout_service import (
    CONFIRMATION_TTL_MINUTES,
    ConfirmationExpiredError,
    ConfirmationMismatchError,
    ConfirmationStateError,
    build_confirmation_response,
    validate_confirmation_snapshot,
    validate_confirmation_state,
)


@pytest.fixture
def confirmation():
    return SimpleNamespace(
        id=uuid4(),
        user_id=uuid4(),
        cart_id=uuid4(),
        address_id=uuid4(),
        cart_version=2,
        total_amount=Decimal("500.00"),
        snapshot_hash="a" * 64,
        status="pending",
        required_approvals=1,
        approval_count=0,
        approved_at=None,
        consumed_at=None,
        expires_at=datetime.now(UTC)
        + timedelta(minutes=10),
    )


@pytest.fixture
def snapshot(confirmation):
    return SimpleNamespace(
        user_id=confirmation.user_id,
        cart_id=confirmation.cart_id,
        address_id=confirmation.address_id,
        cart_version=confirmation.cart_version,
        total_amount=confirmation.total_amount,
        snapshot_hash=confirmation.snapshot_hash,
        required_approvals=(
            confirmation.required_approvals
        ),
    )


def test_confirmation_ttl():
    assert CONFIRMATION_TTL_MINUTES == 10


def test_pending_confirmation_is_valid(
    confirmation,
):
    validate_confirmation_state(
        confirmation
    )


def test_pending_cannot_authorize_order(
    confirmation,
):
    with pytest.raises(
        ConfirmationStateError,
        match="Explicit user approval",
    ):
        validate_confirmation_state(
            confirmation,
            require_approved=True,
        )


def test_approved_confirmation_is_valid(
    confirmation,
):
    confirmation.status = "approved"
    confirmation.approval_count = 1
    confirmation.approved_at = datetime.now(UTC)

    validate_confirmation_state(
        confirmation,
        require_approved=True,
    )


def test_expired_confirmation_rejected(
    confirmation,
):
    confirmation.expires_at = (
        datetime.now(UTC)
        - timedelta(seconds=1)
    )

    with pytest.raises(
        ConfirmationExpiredError
    ):
        validate_confirmation_state(
            confirmation
        )


@pytest.mark.parametrize(
    "status",
    ["revoked", "consumed", "invalid"],
)
def test_unusable_status_rejected(
    confirmation,
    status,
):
    confirmation.status = status

    with pytest.raises(
        ConfirmationStateError
    ):
        validate_confirmation_state(
            confirmation
        )


def test_approved_without_approval_rejected(
    confirmation,
):
    confirmation.status = "approved"

    with pytest.raises(
        ConfirmationStateError
    ):
        validate_confirmation_state(
            confirmation,
            require_approved=True,
        )


def test_approved_without_timestamp_rejected(
    confirmation,
):
    confirmation.status = "approved"
    confirmation.approval_count = 1

    with pytest.raises(
        ConfirmationStateError
    ):
        validate_confirmation_state(
            confirmation
        )


def test_high_value_partial_approval_rejected(
    confirmation,
):
    confirmation.total_amount = Decimal(
        "2500.00"
    )
    confirmation.required_approvals = 2
    confirmation.approval_count = 1

    with pytest.raises(
        ConfirmationStateError
    ):
        validate_confirmation_state(
            confirmation,
            require_approved=True,
        )


def test_high_value_full_approval_valid(
    confirmation,
):
    confirmation.total_amount = Decimal(
        "2500.00"
    )
    confirmation.required_approvals = 2
    confirmation.approval_count = 2
    confirmation.status = "approved"
    confirmation.approved_at = datetime.now(UTC)

    validate_confirmation_state(
        confirmation,
        require_approved=True,
    )


@pytest.mark.parametrize(
    "count",
    [-1, 2, 3],
)
def test_invalid_approval_count_rejected(
    confirmation,
    count,
):
    confirmation.approval_count = count

    with pytest.raises(
        ConfirmationStateError
    ):
        validate_confirmation_state(
            confirmation
        )


@pytest.mark.parametrize(
    "required",
    [0, 3],
)
def test_invalid_approval_requirement_rejected(
    confirmation,
    required,
):
    confirmation.required_approvals = required

    with pytest.raises(
        ConfirmationStateError
    ):
        validate_confirmation_state(
            confirmation
        )


def test_matching_snapshot(
    confirmation,
    snapshot,
):
    validate_confirmation_snapshot(
        confirmation,
        snapshot,
    )


@pytest.mark.parametrize(
    ("field", "new_value"),
    [
        ("user_id", uuid4()),
        ("cart_id", uuid4()),
        ("address_id", uuid4()),
        ("cart_version", 3),
        ("total_amount", Decimal("600.00")),
        ("snapshot_hash", "b" * 64),
        ("required_approvals", 2),
    ],
)
def test_snapshot_mismatch_rejected(
    confirmation,
    snapshot,
    field,
    new_value,
):
    setattr(
        snapshot,
        field,
        new_value,
    )

    with pytest.raises(
        ConfirmationMismatchError
    ):
        validate_confirmation_snapshot(
            confirmation,
            snapshot,
        )


def test_pending_response_not_ready(
    confirmation,
):
    response = build_confirmation_response(
        confirmation
    )

    assert response.ready_to_place is False
    assert response.approval_count == 0
    assert response.status == "pending"


def test_approved_response_ready(
    confirmation,
):
    confirmation.status = "approved"
    confirmation.approval_count = 1
    confirmation.approved_at = datetime.now(UTC)

    response = build_confirmation_response(
        confirmation
    )

    assert response.ready_to_place is True


def test_expired_response_not_ready(
    confirmation,
):
    confirmation.status = "approved"
    confirmation.approval_count = 1
    confirmation.approved_at = datetime.now(UTC)
    confirmation.expires_at = (
        datetime.now(UTC)
        - timedelta(seconds=1)
    )

    response = build_confirmation_response(
        confirmation
    )

    assert response.ready_to_place is False


@pytest.mark.parametrize(
    "status",
    ["revoked", "consumed"],
)
def test_unusable_response_not_ready(
    confirmation,
    status,
):
    confirmation.status = status
    confirmation.approval_count = 1
    confirmation.approved_at = datetime.now(UTC)

    response = build_confirmation_response(
        confirmation
    )

    assert response.ready_to_place is False
