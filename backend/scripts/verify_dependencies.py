
import importlib
import sys
from importlib.metadata import version

DEPENDENCIES = {
    "fastapi": "fastapi",
    "uvicorn": "uvicorn",
    "pydantic": "pydantic",
    "pydantic_settings": "pydantic-settings",
    "sqlalchemy": "SQLAlchemy",
    "alembic": "alembic",
    "psycopg": "psycopg",
    "jwt": "PyJWT",
    "argon2": "argon2-cffi",
    "mcp": "mcp",
    "langgraph": "langgraph",
    "langchain_core": "langchain-core",
    "langchain_google_genai": "langchain-google-genai",
    "langchain_groq": "langchain-groq",
    "httpx": "httpx",
    "sse_starlette": "sse-starlette",
    "pytest": "pytest",
    "pytest_asyncio": "pytest-asyncio",
    "pytest_cov": "pytest-cov",
    "dotenv": "python-dotenv",
    "email_validator": "email-validator",
}


def verify_dependencies() -> bool:
    print("=" * 65)
    print("TWIGGY GENIE - DEPENDENCY VERIFICATION")
    print("=" * 65)

    print(f"Python: {sys.version.split()[0]}")
    print(f"Interpreter: {sys.executable}")
    print(f"Isolated: {sys.prefix != sys.base_prefix}")
    print("-" * 65)

    passed = 0
    failed = 0

    for module_name, package_name in DEPENDENCIES.items():
        try:
            importlib.import_module(module_name)
            installed_version = version(package_name)

            print(
                f"[PASS] {package_name:<25} "
                f"{installed_version}"
            )

            passed += 1

        except Exception as error:  #noqa: BLE001
            # Continue checking the remaining dependencies.
            print(f"[FAIL] {package_name}: {error}")
            failed += 1

    print("-" * 65)
    print(f"Passed: {passed}")
    print(f"Failed: {failed}")
    print(f"Total:  {len(DEPENDENCIES)}")

    if failed == 0:
        print("ALL DEPENDENCY IMPORT CHECKS PASSED.")
    else:
        print("DEPENDENCY VERIFICATION FAILED.")

    return failed == 0


if __name__ == "__main__":
    sys.exit(0 if verify_dependencies() else 1)
