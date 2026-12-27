from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.services import order_event_service as events


def test_order_stream_requires_authentication():
    client = TestClient(app)
    response = client.get("/api/v1/orders/events")
    assert response.status_code == 401


def test_order_stream_rejects_identity_mismatch(monkeypatch):
    monkeypatch.setattr(
        events,
        "decode_access_token",
        lambda token: uuid4(),
    )

    with pytest.raises(events.OrderStreamAuthenticationError):
        events.read_order_statuses(
            uuid4(), "synthetic-token"
        )


@pytest.mark.asyncio
async def test_status_changes_emitted_without_duplicates(monkeypatch):
    order_id = str(uuid4())

    snapshots = iter([
        [{"order_id": order_id, "status": "placed"}],
        [{"order_id": order_id, "status": "placed"}],
        [{"order_id": order_id, "status": "confirmed"}],
        [{"order_id": order_id, "status": "delivered"}],
    ])

    monkeypatch.setattr(
        events,
        "read_order_statuses",
        lambda *args: next(snapshots),
    )

    async def no_sleep(seconds):
        return None

    monkeypatch.setattr(
        events,
        "asyncio",
        SimpleNamespace(sleep=no_sleep),
    )

    frames = [
        frame async for frame in events.stream_order_events(
            uuid4(), "synthetic-token"
        )
    ]

    status_frames = [
        frame for frame in frames
        if frame.startswith("event: order_statuses")
    ]

    assert len(status_frames) == 3
    assert '"placed"' in status_frames[0]
    assert '"confirmed"' in status_frames[1]
    assert '"delivered"' in status_frames[2]
    assert frames[-1].startswith("event: idle")


def test_sse_frame_uses_real_newlines():
    from backend.app.services.order_event_service import (
        encode_order_event,
    )

    frame = encode_order_event("test", {"status": "placed"})

    assert frame.splitlines() == [
        "event: test",
        'data: {"status": "placed"}',
        "",
    ]
