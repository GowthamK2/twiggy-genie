
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import configure_mappers
from sqlalchemy.schema import CreateIndex, CreateTable

from backend.app import models
from backend.app.db.base import Base
from backend.scripts.verify_schema import EXPECTED_TABLES


def test_all_core_tables_registered():
    assert set(Base.metadata.tables) == EXPECTED_TABLES


def test_all_models_exported():
    assert len(models.__all__) == 9


def test_all_relationships_configured():
    configure_mappers()

    assert len(Base.registry.mappers) == 9


def test_all_tables_have_primary_keys():
    for table in Base.metadata.tables.values():
        assert len(table.primary_key.columns) == 1


def test_all_foreign_keys_resolve():
    for table in Base.metadata.tables.values():
        for foreign_key in table.foreign_keys:
            target = foreign_key.column

            assert target.table.name in EXPECTED_TABLES


def test_postgresql_table_ddl_compilation():
    dialect = postgresql.dialect()

    for table in Base.metadata.sorted_tables:
        statement = str(
            CreateTable(table).compile(dialect=dialect)
        )

        assert "CREATE TABLE" in statement


def test_postgresql_index_ddl_compilation():
    dialect = postgresql.dialect()

    for table in Base.metadata.tables.values():
        for index in table.indexes:
            statement = str(
                CreateIndex(index).compile(dialect=dialect)
            )

            assert "INDEX" in statement


def test_schema_dependency_order():
    table_names = [
        table.name
        for table in Base.metadata.sorted_tables
    ]

    positions = {
        name: index
        for index, name in enumerate(table_names)
    }

    for table in Base.metadata.tables.values():
        for foreign_key in table.foreign_keys:
            parent = foreign_key.column.table.name

            assert positions[parent] < positions[table.name]
