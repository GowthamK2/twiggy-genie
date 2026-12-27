
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import configure_mappers
from sqlalchemy.schema import CreateIndex, CreateTable

from backend.app import models
from backend.app.db.base import Base

EXPECTED_TABLES = {
    "group_orders",
    "users",
    "addresses",
    "restaurants",
    "dishes",
    "carts",
    "cart_items",
    "order_confirmations",
    "orders",
    "order_items",
    "conversations",
    "conversation_messages",
}


EXPECTED_MODELS = {
    "GroupOrder",
    "Address",
    "Cart",
    "CartItem",
    "Conversation",
    "ConversationMessage",
    "Dish",
    "Order",
    "OrderConfirmation",
    "OrderItem",
    "Restaurant",
    "User",
}


def verify_schema() -> int:
    print("=" * 60)
    print("TWIGGY GENIE - ORM SCHEMA VERIFICATION")
    print("=" * 60)

    configure_mappers()

    actual_tables = set(Base.metadata.tables)

    missing = EXPECTED_TABLES - actual_tables
    unexpected = actual_tables - EXPECTED_TABLES

    if missing:
        print(f"[FAIL] Missing tables: {sorted(missing)}")
        return 1

    if unexpected:
        print(
            f"[FAIL] Unexpected tables: {sorted(unexpected)}"
        )
        return 1

    print("[PASS] All expected tables registered")

    actual_models = set(models.__all__)

    if actual_models != EXPECTED_MODELS:
        print(
            "[FAIL] Missing models:",
            sorted(EXPECTED_MODELS - actual_models),
        )

        print(
            "[FAIL] Unexpected models:",
            sorted(actual_models - EXPECTED_MODELS),
        )

        return 1

    if len(models.__all__) != len(EXPECTED_MODELS):
        print("[FAIL] Duplicate model exports")
        return 1

    actual_mappers = {
        mapper.class_.__name__
        for mapper in Base.registry.mappers
    }

    if (
        actual_mappers != EXPECTED_MODELS
        or len(Base.registry.mappers) != len(EXPECTED_MODELS)
    ):
        print("[FAIL] Unexpected ORM mapper configuration")
        return 1

    print("[PASS] All expected models exported")
    print("[PASS] ORM relationships configured")

    dialect = postgresql.dialect()

    total_columns = 0
    total_foreign_keys = 0
    total_indexes = 0

    print("\nTABLE DEFINITIONS")
    print("-" * 60)

    for table in Base.metadata.sorted_tables:
        columns = len(table.columns)
        foreign_keys = len(table.foreign_keys)
        indexes = len(table.indexes)

        total_columns += columns
        total_foreign_keys += foreign_keys
        total_indexes += indexes

        print(
            f"{table.name:<24}"
            f" columns={columns:<3}"
            f" foreign_keys={foreign_keys:<3}"
            f" indexes={indexes}"
        )

        CreateTable(table).compile(dialect=dialect)

        for index in table.indexes:
            CreateIndex(index).compile(dialect=dialect)

    print("\n[PASS] PostgreSQL table DDL compilation")
    print("[PASS] PostgreSQL index DDL compilation")

    print("\nSCHEMA SUMMARY")
    print("-" * 60)
    print(f"ORM models: {len(models.__all__)}")
    print(f"Tables: {len(actual_tables)}")
    print(f"Columns: {total_columns}")
    print(f"Foreign keys: {total_foreign_keys}")
    print(f"Explicit indexes: {total_indexes}")

    print("=" * 60)
    print("SCHEMA VERIFICATION SUCCESSFUL")
    print("=" * 60)

    return 0


if __name__ == "__main__":
    raise SystemExit(verify_schema())
