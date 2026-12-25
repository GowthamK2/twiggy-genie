
from decimal import Decimal

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from backend.app.core.config import get_settings
from backend.app.db.session import engine
from backend.app.models import Dish, Restaurant
from backend.scripts import seed_catalogue as seed_module
from backend.scripts.seed_catalogue import (
    insert_records,
    load_catalogue,
    seed_catalogue,
    verify_records,
)


@pytest.fixture(scope="module")
def catalogue():
    """Load the original catalogue once for this test module."""

    return load_catalogue()


@pytest.fixture
def db():
    """Protect the existing development catalogue."""

    settings = get_settings()

    if (
        settings.app_env not in {"development", "testing"}
        or settings.postgres_host not in {"127.0.0.1", "localhost"}
        or settings.postgres_db != "twiggy_genie"
        or settings.postgres_port != 5433
    ):
        pytest.fail(
            "Catalogue tests require local development PostgreSQL"
        )

    with engine.connect() as connection:
        transaction = connection.begin()

        try:
            yield connection
        finally:
            transaction.rollback()


def test_catalogue_source_counts(catalogue):
    restaurants, dishes = catalogue

    assert len(restaurants) == 120
    assert len(dishes) == 3000


def test_original_ids_preserved(catalogue):
    restaurants, dishes = catalogue

    assert {r["id"] for r in restaurants} == {
        f"R{i:03d}" for i in range(1, 121)
    }

    assert {d["id"] for d in dishes} == {
        f"D{i:04d}" for i in range(1, 3001)
    }


def test_all_prices_are_decimal(catalogue):
    _, dishes = catalogue

    assert all(
        isinstance(dish["price"], Decimal)
        for dish in dishes
    )


def test_first_dish_price_preserved(catalogue):
    _, dishes = catalogue

    dish = next(
        item for item in dishes
        if item["id"] == "D0001"
    )

    assert dish["price"] == Decimal("343.00")


def test_zero_spice_records_preserved(catalogue):
    _, dishes = catalogue

    assert sum(
        dish["spice_level"] == 0
        for dish in dishes
    ) == 430


def test_seed_is_idempotent(db, catalogue):
    restaurants, dishes = catalogue

    # Supports both an empty and an already seeded database.
    seed_catalogue(db, restaurants, dishes)

    result = seed_catalogue(
        db,
        restaurants,
        dishes,
    )

    assert result.restaurants_inserted == 0
    assert result.dishes_inserted == 0
    assert result.restaurants_verified == 120
    assert result.dishes_verified == 3000


def test_database_counts(db, catalogue):
    seed_catalogue(db, *catalogue)

    restaurants = Restaurant.__table__
    dishes = Dish.__table__

    restaurant_count = db.execute(
        select(func.count()).select_from(restaurants)
    ).scalar_one()

    dish_count = db.execute(
        select(func.count()).select_from(dishes)
    ).scalar_one()

    assert restaurant_count == 120
    assert dish_count == 3000


def test_all_database_fields_match_source(db, catalogue):
    restaurants, dishes = catalogue

    seed_catalogue(db, restaurants, dishes)

    assert verify_records(
        db,
        Restaurant.__table__,
        restaurants,
    ) == 120

    assert verify_records(
        db,
        Dish.__table__,
        dishes,
    ) == 3000


def test_modified_price_detected(db, catalogue):
    restaurants, dishes = catalogue

    seed_catalogue(db, restaurants, dishes)

    table = Dish.__table__

    db.execute(
        update(table)
        .where(table.c.id == "D0001")
        .values(price=Decimal("999.99"))
    )

    with pytest.raises(
        ValueError,
        match="field price differs from source",
    ):
        verify_records(db, table, dishes)


def test_modified_allergens_detected(db, catalogue):
    restaurants, dishes = catalogue

    seed_catalogue(db, restaurants, dishes)

    table = Dish.__table__

    db.execute(
        update(table)
        .where(table.c.id == "D0001")
        .values(allergens=["peanut"])
    )

    with pytest.raises(
        ValueError,
        match="field allergens differs from source",
    ):
        verify_records(db, table, dishes)


def test_unexpected_catalogue_id_detected(db, catalogue):
    restaurants, dishes = catalogue

    seed_catalogue(db, restaurants, dishes)

    extra = restaurants[0].copy()
    extra["id"] = "T901"

    insert_records(
        db,
        Restaurant.__table__,
        [extra],
    )

    with pytest.raises(
        ValueError,
        match="unexpected IDs",
    ):
        verify_records(
            db,
            Restaurant.__table__,
            restaurants,
        )


def test_duplicate_source_ids_detected(db, catalogue):
    restaurants, _ = catalogue

    duplicate_records = [
        restaurants[0],
        restaurants[0],
    ]

    with pytest.raises(
        ValueError,
        match="Duplicate source IDs",
    ):
        verify_records(
            db,
            Restaurant.__table__,
            duplicate_records,
        )


def test_invalid_batch_size_rejected(db):
    with pytest.raises(
        ValueError,
        match="Batch size must be positive",
    ):
        insert_records(
            db,
            Restaurant.__table__,
            [],
            batch_size=0,
        )


def test_invalid_catalogue_size_rejected(db):
    with pytest.raises(
        ValueError,
        match="Expected exactly 120 restaurants",
    ):
        seed_catalogue(db, [], [])


def test_invalid_dish_count_rejected(db, catalogue):
    restaurants, _ = catalogue

    with pytest.raises(
        ValueError,
        match="Expected exactly 3000 dishes",
    ):
        seed_catalogue(db, restaurants, [])


def test_failed_child_insert_rolls_back_parent(
    db,
    catalogue,
):
    restaurants, dishes = catalogue

    parent = restaurants[0].copy()
    parent["id"] = "T902"

    child = dishes[0].copy()
    child["id"] = "T9001"
    child["restaurant_id"] = "T902"

    # Deliberately violate the price constraint.
    child["price"] = Decimal("-1.00")

    restaurant_table = Restaurant.__table__
    dish_table = Dish.__table__

    with pytest.raises(IntegrityError) as exc_info, db.begin_nested():
        insert_records(
            db,
            restaurant_table,
            [parent],
        )

        insert_records(
            db,
            dish_table,
            [child],
        )

    assert exc_info.value.orig.sqlstate == "23514"
    assert (
        exc_info.value.orig.diag.constraint_name
        == "ck_dishes_price"
    )

    parent_after_rollback = db.execute(
        select(restaurant_table.c.id).where(
            restaurant_table.c.id == "T902"
        )
    ).scalar_one_or_none()

    child_after_rollback = db.execute(
        select(dish_table.c.id).where(
            dish_table.c.id == "T9001"
        )
    ).scalar_one_or_none()

    assert parent_after_rollback is None
    assert child_after_rollback is None


def test_validator_failure_stops_seeding(monkeypatch):
    monkeypatch.setattr(
        seed_module,
        "validate_dataset",
        lambda: False,
    )

    def unexpected_load():
        pytest.fail(
            "Catalogue must not load after failed validation"
        )

    monkeypatch.setattr(
        seed_module,
        "load_catalogue",
        unexpected_load,
    )

    assert seed_module.main() == 1


def test_validator_success_allows_seeding(
    monkeypatch,
    catalogue,
):
    monkeypatch.setattr(
        seed_module,
        "validate_dataset",
        lambda: True,
    )

    monkeypatch.setattr(
        seed_module,
        "load_catalogue",
        lambda: catalogue,
    )

    class FakeEngine:
        def begin(self):
            return self

        def __enter__(self):
            return object()

        def __exit__(self, exc_type, exc, traceback):
            return False

        def dispose(self):
            pass

    calls = []

    def fake_seed(connection, restaurants, dishes):
        calls.append((len(restaurants), len(dishes)))

        return seed_module.SeedResult(
            restaurants_inserted=0,
            dishes_inserted=0,
            restaurants_verified=120,
            dishes_verified=3000,
        )

    monkeypatch.setattr(
        seed_module,
        "engine",
        FakeEngine(),
    )

    monkeypatch.setattr(
        seed_module,
        "seed_catalogue",
        fake_seed,
    )

    assert seed_module.main() == 0
    assert calls == [(120, 3000)]
