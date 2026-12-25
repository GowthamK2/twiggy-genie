
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SQLAlchemyError

from backend.app.db.session import engine
from backend.app.models import Dish, Restaurant
from backend.scripts.validate_dataset import (
    DATA_DIR,
    load_json,
    validate_dataset,
)


@dataclass(frozen=True)
class SeedResult:
    """Summary of a successful catalogue seed operation."""

    restaurants_inserted: int
    dishes_inserted: int
    restaurants_verified: int
    dishes_verified: int


def load_catalogue(
    data_dir: Path = DATA_DIR,
) -> tuple[list[dict], list[dict]]:
    """Load original catalogue records without changing source files."""

    restaurants = load_json(data_dir / "restaurants.json")
    raw_dishes = load_json(data_dir / "dishes.json")

    dishes = []

    for record in raw_dishes:
        dish = record.copy()

        # Preserve exact decimal monetary values.
        dish["price"] = Decimal(str(record["price"]))

        dishes.append(dish)

    return restaurants, dishes


def verify_records(
    connection: Connection,
    table,
    expected_records: list[dict],
) -> int:
    """Compare all stored catalogue fields with source records."""

    expected = {
        record["id"]: record
        for record in expected_records
    }

    if len(expected) != len(expected_records):
        raise ValueError(
            f"Duplicate source IDs detected for {table.name}"
        )

    rows = connection.execute(
        select(table)
    ).mappings().all()

    actual = {
        row["id"]: dict(row)
        for row in rows
    }

    missing_ids = set(expected) - set(actual)
    unexpected_ids = set(actual) - set(expected)

    if missing_ids:
        raise ValueError(
            f"{table.name}: missing IDs: "
            f"{sorted(missing_ids)[:10]}"
        )

    if unexpected_ids:
        raise ValueError(
            f"{table.name}: unexpected IDs: "
            f"{sorted(unexpected_ids)[:10]}"
        )

    for record_id, expected_record in expected.items():
        actual_record = actual[record_id]

        if set(expected_record) != set(actual_record):
            raise ValueError(
                f"{table.name}: field mismatch for {record_id}"
            )

        for field, expected_value in expected_record.items():
            actual_value = actual_record[field]

            if actual_value != expected_value:
                raise ValueError(
                    f"{table.name}: record {record_id}, "
                    f"field {field} differs from source"
                )

    return len(actual)


def insert_records(
    connection: Connection,
    table,
    records: list[dict],
    batch_size: int = 500,
) -> int:
    """Insert records in batches, ignoring existing primary keys."""

    if batch_size < 1:
        raise ValueError("Batch size must be positive")

    inserted_count = 0

    for start in range(0, len(records), batch_size):
        batch = records[start : start + batch_size]

        statement = (
            insert(table)
            .values(batch)
            .on_conflict_do_nothing(
                index_elements=[table.c.id]
            )
            .returning(table.c.id)
        )

        inserted_ids = connection.execute(
            statement
        ).scalars().all()

        inserted_count += len(inserted_ids)

    return inserted_count


def seed_catalogue(
    connection: Connection,
    restaurants: list[dict],
    dishes: list[dict],
) -> SeedResult:
    """Seed and verify the catalogue within a caller-owned transaction."""

    if len(restaurants) != 120:
        raise ValueError("Expected exactly 120 restaurants")

    if len(dishes) != 3000:
        raise ValueError("Expected exactly 3000 dishes")

    restaurant_table = Restaurant.__table__
    dish_table = Dish.__table__

    # Insert parent records before dependent child records.
    restaurants_inserted = insert_records(
        connection,
        restaurant_table,
        restaurants,
    )

    dishes_inserted = insert_records(
        connection,
        dish_table,
        dishes,
    )

    # Verify every field before the caller commits.
    restaurants_verified = verify_records(
        connection,
        restaurant_table,
        restaurants,
    )

    dishes_verified = verify_records(
        connection,
        dish_table,
        dishes,
    )

    return SeedResult(
        restaurants_inserted=restaurants_inserted,
        dishes_inserted=dishes_inserted,
        restaurants_verified=restaurants_verified,
        dishes_verified=dishes_verified,
    )


def main() -> int:
    """Validate, seed and verify the complete catalogue."""

    print("=" * 60)
    print("TWIGGY GENIE - CATALOGUE SEEDING")
    print("=" * 60)

    try:
        validation_result = validate_dataset()

        if validation_result is not True:
            print("[FAIL] Dataset validation failed")
            return 1

        restaurants, dishes = load_catalogue()

        print()
        print("Starting catalogue transaction...")

        with engine.begin() as connection:
            result = seed_catalogue(
                connection,
                restaurants,
                dishes,
            )

        print()
        print("SEEDING RESULTS")
        print("-" * 60)
        print(
            f"Restaurants inserted : "
            f"{result.restaurants_inserted}"
        )
        print(
            f"Dishes inserted      : "
            f"{result.dishes_inserted}"
        )
        print(
            f"Restaurants verified : "
            f"{result.restaurants_verified}"
        )
        print(
            f"Dishes verified      : "
            f"{result.dishes_verified}"
        )
        print(
            f"Total verified       : "
            f"{result.restaurants_verified + result.dishes_verified}"
        )

        print()
        print("[PASS] All catalogue fields match source")
        print("[PASS] Original dataset IDs preserved")
        print("[PASS] Transaction committed")
        print("=" * 60)
        print("CATALOGUE SEEDING SUCCESSFUL")
        print("=" * 60)

        return 0

    except SQLAlchemyError as exc:
        print(f"[FAIL] Database error: {type(exc).__name__}")
        print("[FAIL] Seed transaction not completed")
        return 1

    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"[FAIL] {exc}")
        print("[FAIL] Seed transaction not completed")
        return 1

    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
