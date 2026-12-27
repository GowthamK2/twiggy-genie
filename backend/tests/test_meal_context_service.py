from datetime import UTC, datetime

import httpx
import pytest

from backend.app.services import meal_context_service
from backend.app.services.meal_context_service import (
    MealContext,
    WeatherSnapshot,
    fetch_weather,
    is_context_only_discovery,
    meal_period,
    requests_meal_context,
)


def test_meal_period_boundaries():
    assert meal_period(8) == "breakfast"
    assert meal_period(12) == "lunch"
    assert meal_period(16) == "evening snack"
    assert meal_period(20) == "dinner"
    assert meal_period(1) == "late-night meal"


def test_context_intent_is_bounded():
    message = "Recommend food based on current time and weather"

    assert requests_meal_context(message)
    assert is_context_only_discovery(message)

    assert not requests_meal_context("Add food to cart")
    assert not requests_meal_context("Recommend vegetarian food")

    assert not is_context_only_discovery(
        "Recommend chicken biryani based on current weather"
    )


def test_rainy_weather_affects_ranking():
    context = MealContext(
        city="Bengaluru",
        period="evening snack",
        local_time="16:00",
        weather_requested=True,
        weather=WeatherSnapshot(21.0, "rainy or stormy"),
    )

    assert context.score("Samosa") > context.score("Butter Chicken")
    assert "Open-Meteo" in context.summary()


@pytest.mark.asyncio
async def test_weather_success():
    def handler(request):
        assert request.url.host == "api.open-meteo.com"

        return httpx.Response(
            200,
            json={
                "current": {
                    "temperature_2m": 28.5,
                    "weather_code": 0,
                },
            },
        )

    result = await fetch_weather(
        "Bengaluru",
        transport=httpx.MockTransport(handler),
    )

    assert result == WeatherSnapshot(28.5, "clear")


@pytest.mark.asyncio
async def test_weather_timeout_is_safe():
    def handler(request):
        raise httpx.ReadTimeout(
            "synthetic timeout",
            request=request,
        )

    result = await fetch_weather(
        "Bengaluru",
        transport=httpx.MockTransport(handler),
    )

    assert result is None


@pytest.mark.asyncio
async def test_invalid_weather_payload():
    def handler(request):
        return httpx.Response(
            200,
            json={"current": {"temperature_2m": "invalid"}},
        )

    assert await fetch_weather(
        "Chennai",
        transport=httpx.MockTransport(handler),
    ) is None


@pytest.mark.asyncio
async def test_weather_failure_preserves_time_context(monkeypatch):
    async def unavailable(city):
        return None

    monkeypatch.setattr(
        meal_context_service,
        "fetch_weather",
        unavailable,
    )

    result = await meal_context_service.load_meal_context(
        "Bengaluru",
        weather_requested=True,
        now=datetime(2026, 12, 27, 7, 0, tzinfo=UTC),
    )

    assert result.local_time == "12:30"
    assert result.period == "lunch"
    assert result.weather is None
    assert result.score("Chicken Biryani") > result.score("Samosa")
    assert "Live weather unavailable" in result.summary()
