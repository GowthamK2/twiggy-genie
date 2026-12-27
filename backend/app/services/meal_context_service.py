import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone

import httpx

IST = timezone(timedelta(hours=5, minutes=30), "IST")

WEATHER_URL = "https://api.open-meteo.com/v1/forecast"

CITY_COORDINATES = {
    "bengaluru": (12.9716, 77.5946),
    "bangalore": (12.9716, 77.5946),
    "chennai": (13.0827, 80.2707),
    "hyderabad": (17.3850, 78.4867),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "new delhi": (28.6139, 77.2090),
    "pune": (18.5204, 73.8567),
}

MEAL_KEYWORDS = {
    "breakfast": ("idli", "dosa", "upma", "poha", "paratha"),
    "lunch": ("rice", "biryani", "thali", "curry", "meals"),
    "evening snack": ("samosa", "roll", "chaat", "pakora", "sandwich"),
    "dinner": ("biryani", "rice", "naan", "roti", "curry"),
    "late-night meal": ("roll", "sandwich", "noodles", "soup"),
}

RAIN_CODES = {
    51, 53, 55, 56, 57, 61, 63, 65, 66, 67,
    80, 81, 82, 95, 96, 99,
}


def requests_meal_context(message: str) -> bool:
    return bool(
        re.search(
            r"\b(?:recommend|suggest|find|show|"
            r"what should i eat|what can i eat)\b",
            message,
            re.IGNORECASE,
        )
        and re.search(
            r"\b(?:weather|current time|time of day|"
            r"right now|eat now)\b",
            message,
            re.IGNORECASE,
        )
        and not re.search(
            r"\b(?:cart|checkout|purchase|cancel|pay|track)\b",
            message,
            re.IGNORECASE,
        )
    )


def is_context_only_discovery(message: str) -> bool:
    """Recognize contextual discovery with supported restrictions."""

    amount = (
        r"(?:\d{1,3}(?:,\d{3})+|\d+)"
        r"(?:\.\d{1,2})?"
    )

    budget = (
        r"(?:under|below|within|up\s+to|"
        r"less\s+than|at\s+most|"
        r"budget(?:\s+of)?)\s*"
        rf"(?:\u20b9|rs\.?|inr)?\s*{amount}"
        r"(?:\s+rupees?)?"
    )

    allergen = (
        r"(?:peanuts?|groundnuts?|dairy|milk|gluten|"
        r"wheat|soy|soya|eggs?|tree nuts?|almonds|"
        r"cashews|nuts|shellfish|shrimp|prawns|crab)"
    )

    exclusions = (
        r"(?:no|without|avoid|exclude)\s+"
        rf"{allergen}"
        rf"(?:\s*(?:,|and|or)\s*{allergen})*"
    )

    suffix = (
        rf"(?:\s+{budget})?"
        rf"(?:[,\s]+{exclusions})?"
        r"[.!?]?"
    )

    return bool(
        re.fullmatch(
            r"(?:please\s+)?"
            r"(?:recommend|suggest|find|show)\s+"
            r"(?:(?:me|for me)\s+)?"
            r"(?:some\s+)?"
            r"(?:spicy\s+)?"
            r"(?:(?:non[\s-]?veg(?:etarian)?|"
            r"veg(?:etarian)?|jain)\s+)?"
            r"(?:food|dishes|meals|options|something"
            r"(?:\s+suitable)?)\s+"
            r"(?:(?:based on|for|considering)\s+)?"
            r"(?:the\s+)?"
            r"(?:current time and weather|"
            r"weather and current time|"
            r"current weather|weather|current time|"
            r"time of day|right now)"
            + suffix,
            message.strip(),
            re.IGNORECASE,
        )
        or re.fullmatch(
            r"what (?:should|can) i eat (?:right )?now"
            + suffix,
            message.strip(),
            re.IGNORECASE,
        )
    )


def meal_period(hour: int) -> str:
    if 5 <= hour < 11:
        return "breakfast"
    if 11 <= hour < 15:
        return "lunch"
    if 15 <= hour < 18:
        return "evening snack"
    if 18 <= hour < 23:
        return "dinner"
    return "late-night meal"


def weather_condition(code: int) -> str | None:
    if code == 0:
        return "clear"
    if code in {1, 2, 3}:
        return "cloudy"
    if code in {45, 48}:
        return "foggy"
    if code in RAIN_CODES:
        return "rainy or stormy"
    if code in {71, 73, 75, 77, 85, 86}:
        return "snowy"
    return None


@dataclass(frozen=True)
class WeatherSnapshot:
    temperature_c: float
    condition: str


@dataclass(frozen=True)
class MealContext:
    city: str | None
    period: str
    local_time: str
    weather_requested: bool
    weather: WeatherSnapshot | None = None

    def score(self, dish_name: str) -> int:
        name = dish_name.casefold()

        keywords = MEAL_KEYWORDS[self.period]

        score = int(any(
            re.search(rf"\b{re.escape(word)}\b", name)
            for word in keywords
        ))

        weather_keywords = ()

        if self.weather is not None:
            if self.weather.condition == "rainy or stormy":
                weather_keywords = (
                    "soup", "pakora", "samosa", "tea", "chai"
                )
            elif self.weather.temperature_c >= 32:
                weather_keywords = (
                    "lassi", "juice", "salad", "raita", "buttermilk"
                )
            elif self.weather.temperature_c <= 20:
                weather_keywords = (
                    "soup", "curry", "tea", "chai"
                )

        score += 2 * int(any(
            re.search(rf"\b{re.escape(word)}\b", name)
            for word in weather_keywords
        ))

        return score

    def summary(self) -> str:
        text = (
            f"Food context: {self.local_time} IST "
            f"({self.period})."
        )

        if self.weather is not None:
            text += (
                f" {self.city}: "
                f"{self.weather.temperature_c:.1f} C, "
                f"{self.weather.condition}."
                " Weather model estimate from "
                "[Open-Meteo](https://open-meteo.com/) "
                "([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); "
                "conditions grouped for display)."
            )

        elif self.weather_requested:
            text += (
                " Live weather unavailable. "
                "Using time-of-day context only."
            )

        return text


async def fetch_weather(
    city: str | None,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> WeatherSnapshot | None:
    if not city:
        return None

    coordinates = CITY_COORDINATES.get(
        city.strip().casefold()
    )

    if coordinates is None:
        return None

    try:
        async with httpx.AsyncClient(
            timeout=3.0,
            transport=transport,
        ) as client:
            response = await client.get(
                WEATHER_URL,
                params={
                    "latitude": coordinates[0],
                    "longitude": coordinates[1],
                    "current": "temperature_2m,weather_code",
                    "temperature_unit": "celsius",
                    "timezone": "Asia/Kolkata",
                },
            )

            response.raise_for_status()

        current = response.json()["current"]

        temperature = current["temperature_2m"]
        code = current["weather_code"]

        if (
            type(temperature) not in (int, float)
            or not -100 <= temperature <= 70
            or type(code) is not int
        ):
            return None

        condition = weather_condition(code)

        if condition is None:
            return None

        return WeatherSnapshot(
            temperature_c=float(temperature),
            condition=condition,
        )

    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return None


async def load_meal_context(
    city: str | None,
    *,
    weather_requested: bool,
    now: datetime | None = None,
) -> MealContext:
    local_now = (
        now or datetime.now(UTC)
    ).astimezone(IST)

    weather = (
        await fetch_weather(city)
        if weather_requested
        else None
    )

    return MealContext(
        city=city,
        period=meal_period(local_now.hour),
        local_time=local_now.strftime("%H:%M"),
        weather_requested=weather_requested,
        weather=weather,
    )
