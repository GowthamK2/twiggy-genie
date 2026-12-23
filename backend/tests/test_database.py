
from sqlalchemy import text

from backend.app.core.config import get_settings
from backend.app.db.session import SessionLocal, engine, get_db


def test_database_engine_connection():
    with engine.connect() as connection:
        result = connection.execute(
            text("SELECT 1")
        ).scalar_one()

    assert result == 1


def test_database_identity():
    settings = get_settings()

    with engine.connect() as connection:
        identity = connection.execute(
            text("SELECT current_database(), current_user")
        ).one()

    assert identity[0] == settings.postgres_db
    assert identity[1] == settings.postgres_user


def test_database_session_query():
    with SessionLocal() as session:
        result = session.execute(
            text("SELECT 10 + 20")
        ).scalar_one()

    assert result == 30


def test_database_dependency():
    dependency = get_db()

    try:
        session = next(dependency)

        result = session.execute(
            text("SELECT 1")
        ).scalar_one()

        assert result == 1

    finally:
        dependency.close()


def test_database_transaction_rollback():
    with SessionLocal() as session:
        session.execute(
            text(
                "CREATE TEMP TABLE twiggy_rollback_test "
                "(id INTEGER PRIMARY KEY)"
            )
        )

        session.execute(
            text(
                "INSERT INTO twiggy_rollback_test "
                "(id) VALUES (1)"
            )
        )

        session.rollback()

        result = session.execute(
            text(
                "SELECT to_regclass("
                "'pg_temp.twiggy_rollback_test')"
            )
        ).scalar_one()

        assert result is None
