
from sqlalchemy import CheckConstraint, UniqueConstraint
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import configure_mappers
from sqlalchemy.schema import CreateIndex, CreateTable

from backend.app import models
from backend.app.db.base import Base
from backend.scripts.verify_schema import (
    EXPECTED_MODELS,
    EXPECTED_TABLES,
)

# ==========================================================
# EXISTING CORE SCHEMA TESTS
# ==========================================================


def test_all_core_tables_registered():
    assert set(Base.metadata.tables) == EXPECTED_TABLES


def test_all_models_exported():
    assert len(models.__all__) == len(EXPECTED_MODELS)
    assert set(models.__all__) == EXPECTED_MODELS


def test_all_relationships_configured():
    configure_mappers()

    assert len(Base.registry.mappers) == len(EXPECTED_MODELS)

    actual_models = {
        mapper.class_.__name__
        for mapper in Base.registry.mappers
    }

    assert actual_models == EXPECTED_MODELS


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


# ==========================================================
# CONVERSATION SCHEMA TESTS
# ==========================================================


def test_conversation_owner_foreign_key():
    table = Base.metadata.tables["conversations"]

    foreign_keys = list(
        table.c.user_id.foreign_keys
    )

    assert len(foreign_keys) == 1

    foreign_key = foreign_keys[0]

    assert foreign_key.target_fullname == "users.id"
    assert foreign_key.ondelete == "CASCADE"
    assert table.c.user_id.nullable is False


def test_conversation_message_foreign_key():
    table = Base.metadata.tables[
        "conversation_messages"
    ]

    foreign_keys = list(
        table.c.conversation_id.foreign_keys
    )

    assert len(foreign_keys) == 1

    foreign_key = foreign_keys[0]

    assert (
        foreign_key.target_fullname
        == "conversations.id"
    )

    assert foreign_key.ondelete == "CASCADE"
    assert table.c.conversation_id.nullable is False


def test_conversation_context_uses_jsonb():
    table = Base.metadata.tables["conversations"]

    assert isinstance(
        table.c.context.type,
        postgresql.JSONB,
    )

    assert table.c.context.nullable is False
    assert table.c.context.server_default is not None


def test_conversation_message_payload_uses_jsonb():
    table = Base.metadata.tables[
        "conversation_messages"
    ]

    assert isinstance(
        table.c.payload.type,
        postgresql.JSONB,
    )

    assert table.c.payload.nullable is False


def test_conversation_message_sequence_is_unique():
    table = Base.metadata.tables[
        "conversation_messages"
    ]

    constraints = [
        constraint
        for constraint in table.constraints
        if isinstance(
            constraint,
            UniqueConstraint,
        )
    ]

    assert any(
        constraint.name
        == "uq_conversation_messages_sequence"
        and list(constraint.columns.keys())
        == ["conversation_id", "sequence"]
        for constraint in constraints
    )


def test_conversation_check_constraints():
    table = Base.metadata.tables["conversations"]

    constraints = {
        constraint.name
        for constraint in table.constraints
        if isinstance(
            constraint,
            CheckConstraint,
        )
    }

    assert constraints == {
        "ck_conversations_status",
        "ck_conversations_version",
        "ck_conversations_next_sequence",
        "ck_conversations_context_object",
    }


def test_conversation_message_check_constraints():
    table = Base.metadata.tables[
        "conversation_messages"
    ]

    constraints = {
        constraint.name
        for constraint in table.constraints
        if isinstance(
            constraint,
            CheckConstraint,
        )
    }

    assert constraints == {
        "ck_conversation_messages_role",
        "ck_conversation_messages_sequence",
        "ck_conversation_messages_payload",
    }


def test_conversation_lookup_indexes():
    conversations = Base.metadata.tables[
        "conversations"
    ]

    messages = Base.metadata.tables[
        "conversation_messages"
    ]

    assert any(
        list(index.columns.keys()) == ["user_id"]
        for index in conversations.indexes
    )

    assert any(
        list(index.columns.keys())
        == ["conversation_id"]
        for index in messages.indexes
    )
