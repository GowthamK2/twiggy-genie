
import json
from decimal import Decimal
from pathlib import Path

from sqlalchemy import Numeric
from sqlalchemy.orm import configure_mappers

from backend.app.db.base import Base
from backend.app.models import Dish, Restaurant

DATA_DIR = (
    Path(__file__).resolve().parents[2]
    / "data"
    / "twiggy_genie_v1"
)


def test_catalogue_tables_registered():
    assert "restaurants" in Base.metadata.tables
    assert "dishes" in Base.metadata.tables


def test_restaurant_primary_key():
    columns = Restaurant.__table__.primary_key.columns

    assert list(columns.keys()) == ["id"]


def test_dish_primary_key():
    columns = Dish.__table__.primary_key.columns

    assert list(columns.keys()) == ["id"]


def test_dish_restaurant_foreign_key():
    foreign_keys = Dish.__table__.c.restaurant_id.foreign_keys

    assert len(foreign_keys) == 1

    foreign_key = next(iter(foreign_keys))

    assert foreign_key.target_fullname == "restaurants.id"
    assert foreign_key.ondelete == "RESTRICT"


def test_restaurant_dish_relationship():
    configure_mappers()

    restaurant = Restaurant(id="R001")
    dish = Dish(id="D0001")

    restaurant.dishes.append(dish)

    assert dish.restaurant is restaurant
    assert dish in restaurant.dishes


def test_dish_price_uses_numeric():
    price_type = Dish.__table__.c.price.type

    assert isinstance(price_type, Numeric)
    assert price_type.precision == 10
    assert price_type.scale == 2


def test_restaurant_dataset_mapping():
    records = json.loads(
        (DATA_DIR / "restaurants.json").read_text(
            encoding="utf-8"
        )
    )

    record = records[0]
    restaurant = Restaurant(**record)

    assert restaurant.id == record["id"]
    assert restaurant.city == record["city"]
    assert restaurant.description == record["description"]
    assert restaurant.is_open == record["is_open"]


def test_dish_dataset_mapping():
    records = json.loads(
        (DATA_DIR / "dishes.json").read_text(
            encoding="utf-8"
        )
    )

    record = records[0].copy()
    record["price"] = Decimal(str(record["price"]))

    dish = Dish(**record)

    assert dish.id == record["id"]
    assert dish.restaurant_id == record["restaurant_id"]
    assert dish.price == record["price"]
    assert dish.allergens == record["allergens"]


def test_spice_level_zero_preserved():
    dish = Dish(spice_level=0)

    assert dish.spice_level == 0


def test_catalogue_dataset_fields():
    restaurants = json.loads(
        (DATA_DIR / "restaurants.json").read_text(
            encoding="utf-8"
        )
    )

    dishes = json.loads(
        (DATA_DIR / "dishes.json").read_text(
            encoding="utf-8"
        )
    )

    restaurant_columns = set(
        Restaurant.__table__.columns.keys()
    )

    dish_columns = set(
        Dish.__table__.columns.keys()
    )

    assert all(
        set(record) == restaurant_columns
        for record in restaurants
    )

    assert all(
        set(record) == dish_columns
        for record in dishes
    )
