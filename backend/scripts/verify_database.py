
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from backend.app.core.config import get_settings
from backend.app.db.session import SessionLocal, engine


def verify_database() -> int:
    settings = get_settings()

    print("=" * 55)
    print("TWIGGY GENIE - DATABASE VERIFICATION")
    print("=" * 55)

    print(f"Database host : {settings.postgres_host}")
    print(f"Database port : {settings.postgres_port}")
    print(f"Database name : {settings.postgres_db}")
    print(f"Database user : {settings.postgres_user}")

    try:
        if not settings.postgres_password.get_secret_value():
            print("[FAIL] Database password is not configured.")
            return 1

        with engine.connect() as connection:
            result = connection.execute(
                text("SELECT 1")
            ).scalar_one()

            if result != 1:
                print("[FAIL] Unexpected query result.")
                return 1

            print("[PASS] SQLAlchemy engine connection")

            version = connection.execute(
                text("SHOW server_version")
            ).scalar_one()

            print(f"[PASS] PostgreSQL version: {version}")

        with SessionLocal() as session:
            identity = session.execute(
                text(
                    "SELECT current_database(), current_user"
                )
            ).one()

            database_name, database_user = identity

            if (
                database_name != settings.postgres_db
                or database_user != settings.postgres_user
            ):
                print("[FAIL] Unexpected database identity.")
                return 1

            print("[PASS] Database session connection")
            print(f"[PASS] Connected database: {database_name}")
            print(f"[PASS] Authenticated user: {database_user}")

        print("=" * 55)
        print("DATABASE VERIFICATION SUCCESSFUL")
        print("=" * 55)

        return 0

    except SQLAlchemyError as exc:
        print(f"[FAIL] Database error: {type(exc).__name__}")
        print("Check Docker status and database configuration.")
        return 1

    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(verify_database())
