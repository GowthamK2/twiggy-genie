
import math
from dataclasses import dataclass

EARTH_RADIUS_KM = 6371.0
ROAD_DISTANCE_MULTIPLIER = 1.3
AVERAGE_SPEED_KMH = 25.0
MIN_TRAVEL_MINUTES = 5


@dataclass(frozen=True)
class DeliveryEstimate:
    straight_line_km: float
    estimated_road_km: float
    prep_minutes: int
    travel_minutes: int
    eta_minutes: int


def validate_coordinates(
    lat: float,
    lng: float,
) -> None:
    if not math.isfinite(lat) or not math.isfinite(lng):
        raise ValueError("Coordinates must be finite")

    if not -90 <= lat <= 90:
        raise ValueError("Invalid latitude")

    if not -180 <= lng <= 180:
        raise ValueError("Invalid longitude")


def haversine_distance(
    lat1: float,
    lng1: float,
    lat2: float,
    lng2: float,
) -> float:
    validate_coordinates(lat1, lng1)
    validate_coordinates(lat2, lng2)

    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)

    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lng2 - lng1)

    a = (
        math.sin(delta_phi / 2) ** 2
        + math.cos(phi1)
        * math.cos(phi2)
        * math.sin(delta_lambda / 2) ** 2
    )

    a = max(0.0, min(1.0, a))

    c = 2 * math.atan2(
        math.sqrt(a),
        math.sqrt(1 - a),
    )

    return EARTH_RADIUS_KM * c


def estimate_delivery(
    restaurant_lat: float,
    restaurant_lng: float,
    customer_lat: float,
    customer_lng: float,
    prep_minutes: int,
) -> DeliveryEstimate:
    if prep_minutes < 0:
        raise ValueError(
            "Preparation time cannot be negative"
        )

    distance = haversine_distance(
        restaurant_lat,
        restaurant_lng,
        customer_lat,
        customer_lng,
    )

    road_distance = (
        distance * ROAD_DISTANCE_MULTIPLIER
    )

    travel_minutes = max(
        MIN_TRAVEL_MINUTES,
        math.ceil(
            road_distance
            / AVERAGE_SPEED_KMH
            * 60
        ),
    )

    return DeliveryEstimate(
        straight_line_km=round(distance, 3),
        estimated_road_km=round(road_distance, 3),
        prep_minutes=prep_minutes,
        travel_minutes=travel_minutes,
        eta_minutes=prep_minutes + travel_minutes,
    )
