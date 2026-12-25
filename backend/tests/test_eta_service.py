
import pytest

from backend.app.services.eta_service import (
    estimate_delivery,
    haversine_distance,
)


def test_same_location_distance():
    assert haversine_distance(
        13.0827, 80.2707,
        13.0827, 80.2707,
    ) == pytest.approx(0.0)


def test_known_distance():
    distance = haversine_distance(
        0, 0, 0, 1
    )

    assert distance == pytest.approx(
        111.195,
        abs=0.01,
    )


def test_distance_symmetry():
    forward = haversine_distance(
        13.08, 80.27,
        13.10, 80.29,
    )

    backward = haversine_distance(
        13.10, 80.29,
        13.08, 80.27,
    )

    assert forward == pytest.approx(backward)


@pytest.mark.parametrize(
    "lat,lng",
    [
        (91, 80),
        (-91, 80),
        (13, 181),
        (13, -181),
        (float("nan"), 80),
        (13, float("inf")),
    ],
)
def test_invalid_coordinates(lat, lng):
    with pytest.raises(ValueError):
        haversine_distance(
            lat, lng, 13, 80
        )


def test_minimum_travel_time():
    result = estimate_delivery(
        13, 80, 13, 80, 10
    )

    assert result.travel_minutes == 5
    assert result.eta_minutes == 15


def test_eta_components():
    result = estimate_delivery(
        13.0827, 80.2707,
        13.1000, 80.2900,
        12,
    )

    assert result.prep_minutes == 12
    assert result.travel_minutes == 9
    assert result.eta_minutes == 21


def test_road_distance_multiplier():
    result = estimate_delivery(
        13, 80, 13.01, 80.01, 10
    )

    assert result.estimated_road_km == pytest.approx(
        result.straight_line_km * 1.3,
        abs=0.002,
    )


def test_negative_preparation_time():
    with pytest.raises(ValueError):
        estimate_delivery(
            13, 80, 13, 80, -1
        )


def test_longer_distance_increases_eta():
    nearby = estimate_delivery(
        13, 80, 13.01, 80.01, 10
    )

    distant = estimate_delivery(
        13, 80, 13.1, 80.1, 10
    )

    assert distant.eta_minutes > nearby.eta_minutes


def test_zero_preparation_time():
    result = estimate_delivery(
        13, 80, 13, 80, 0
    )

    assert result.eta_minutes == 5
