
import json
from pathlib import Path

import pytest

DATA_DIR = (
    Path(__file__).resolve().parents[2]
    / "data"
    / "twiggy_genie_v1"
)


@pytest.fixture(scope="module")
def restaurants():
    with (DATA_DIR / "restaurants.json").open(
        encoding="utf-8"
    ) as file:
        return json.load(file)


@pytest.fixture(scope="module")
def dishes():
    with (DATA_DIR / "dishes.json").open(
        encoding="utf-8"
    ) as file:
        return json.load(file)


def test_restaurant_count(restaurants):
    assert len(restaurants) == 120


def test_dish_count(dishes):
    assert len(dishes) == 3000


def test_unique_restaurant_ids(restaurants):
    ids = {restaurant["id"] for restaurant in restaurants}
    assert len(ids) == len(restaurants)


def test_unique_dish_ids(dishes):
    ids = {dish["id"] for dish in dishes}
    assert len(ids) == len(dishes)


def test_dish_restaurant_relationship(dishes, restaurants):
    restaurant_ids = {
        restaurant["id"] for restaurant in restaurants
    }

    assert all(
        dish["restaurant_id"] in restaurant_ids
        for dish in dishes
    )


def test_spice_level_range(dishes):
    assert all(
        type(dish["spice_level"]) is int
        and 0 <= dish["spice_level"] <= 5
        for dish in dishes
    )


def test_zero_spice_records_preserved(dishes):
    zero_spice_dishes = [
        dish for dish in dishes
        if dish["spice_level"] == 0
    ]

    assert len(zero_spice_dishes) == 430


def test_original_dish_ids_preserved(dishes):
    actual_ids = {dish["id"] for dish in dishes}

    expected_ids = {
        f"D{i:04d}" for i in range(1, 3001)
    }

    assert actual_ids == expected_ids
