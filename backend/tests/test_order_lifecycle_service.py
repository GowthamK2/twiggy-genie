
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest

from backend.app.services.order_lifecycle_service import (
    build_tracking_response,
    calculate_order_status,
    calculate_remaining_minutes,
    can_cancel_order,
    elapsed_seconds,
    synchronize_order_status,
)
from backend.app.services.order_service import (
    OrderConflictError,
)

START_TIME = datetime(
    2026,
    12,
    25,
    12,
    0,
    tzinfo=UTC,
)


@pytest.fixture
def order():
    return SimpleNamespace(
        id=uuid4(),
        status="placed",
        eta_minutes=20,
        created_at=START_TIME,
        updated_at=START_TIME,
        cancellation_reason=None,
    )


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (0, "placed"),
        (119, "placed"),
        (120, "confirmed"),
        (299, "confirmed"),
        (300, "preparing"),
        (779, "preparing"),
        (780, "out_for_delivery"),
        (1199, "out_for_delivery"),
        (1200, "delivered"),
        (1800, "delivered"),
    ],
)
def test_order_status_progression(
    order,
    seconds,
    expected,
):
    now = START_TIME + timedelta(
        seconds=seconds
    )

    assert (
        calculate_order_status(order, now)
        == expected
    )


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (0, 20),
        (60, 19),
        (61, 19),
        (600, 10),
        (1199, 1),
        (1200, 0),
        (1800, 0),
    ],
)
def test_remaining_delivery_minutes(
    order,
    seconds,
    expected,
):
    now = START_TIME + timedelta(
        seconds=seconds
    )

    assert (
        calculate_remaining_minutes(
            order,
            now,
        )
        == expected
    )


@pytest.mark.parametrize(
    "status",
    ["delivered", "cancelled"],
)
def test_terminal_status_preserved(
    order,
    status,
):
    order.status = status

    now = START_TIME + timedelta(
        hours=2
    )

    assert (
        calculate_order_status(order, now)
        == status
    )

    assert (
        calculate_remaining_minutes(
            order,
            now,
        )
        == 0
    )


def test_status_never_regresses(order):
    order.status = "out_for_delivery"

    now = START_TIME + timedelta(
        minutes=1
    )

    assert (
        calculate_order_status(order, now)
        == "out_for_delivery"
    )


def test_negative_elapsed_time_clamped(
    order,
):
    now = START_TIME - timedelta(
        minutes=5
    )

    assert elapsed_seconds(
        order,
        now,
    ) == 0

    assert (
        calculate_order_status(order, now)
        == "placed"
    )


def test_zero_eta_delivered(order):
    order.eta_minutes = 0

    assert (
        calculate_order_status(
            order,
            START_TIME,
        )
        == "delivered"
    )


def test_invalid_status_rejected(order):
    order.status = "invalid"

    with pytest.raises(
        OrderConflictError
    ):
        calculate_order_status(
            order,
            START_TIME,
        )


def test_synchronize_advances_status(
    order,
):
    now = START_TIME + timedelta(
        minutes=6
    )

    changed = synchronize_order_status(
        order,
        now,
    )

    assert changed is True
    assert order.status == "preparing"
    assert order.updated_at == now


def test_synchronize_unchanged_status(
    order,
):
    now = START_TIME + timedelta(
        seconds=10
    )

    changed = synchronize_order_status(
        order,
        now,
    )

    assert changed is False
    assert order.status == "placed"
    assert order.updated_at == START_TIME


@pytest.mark.parametrize(
    ("minutes", "expected"),
    [
        (0, True),
        (2, True),
        (4, True),
        (5, False),
        (13, False),
        (20, False),
    ],
)
def test_cancellation_window(
    order,
    minutes,
    expected,
):
    now = START_TIME + timedelta(
        minutes=minutes
    )

    assert (
        can_cancel_order(order, now)
        is expected
    )


@pytest.mark.parametrize(
    "status",
    ["cancelled", "delivered"],
)
def test_terminal_order_cannot_cancel(
    order,
    status,
):
    order.status = status

    assert not can_cancel_order(
        order,
        START_TIME,
    )


def test_tracking_response(order):
    now = START_TIME + timedelta(
        minutes=6
    )

    synchronize_order_status(
        order,
        now,
    )

    response = build_tracking_response(
        order,
        now,
    )

    assert response.order_id == order.id
    assert response.status == "preparing"
    assert response.eta_minutes == 20
    assert response.remaining_minutes == 14
    assert response.cancellation_allowed is False
    assert response.updated_at == now
    assert response.message


def test_cancelled_tracking_response(
    order,
):
    order.status = "cancelled"

    response = build_tracking_response(
        order,
        START_TIME,
    )

    assert response.status == "cancelled"
    assert response.remaining_minutes == 0
    assert response.cancellation_allowed is False


def test_delivered_tracking_response(
    order,
):
    now = START_TIME + timedelta(
        minutes=25
    )

    synchronize_order_status(
        order,
        now,
    )

    response = build_tracking_response(
        order,
        now,
    )

    assert response.status == "delivered"
    assert response.remaining_minutes == 0
    assert response.cancellation_allowed is False
