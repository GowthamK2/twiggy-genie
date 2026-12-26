
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import (
    BaseSettings,
    SettingsConfigDict,
)
from sqlalchemy import URL, make_url

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    # Application configuration

    app_name: str = "Twiggy Genie"
    app_version: str = "0.1.0"

    app_env: Literal[
        "development",
        "testing",
        "production",
    ] = "development"

    app_debug: bool = False

    api_prefix: str = "/api/v1"

    host: str = "127.0.0.1"

    port: int = Field(
        default=8000,
        ge=1,
        le=65535,
    )

    log_level: Literal[
        "DEBUG",
        "INFO",
        "WARNING",
        "ERROR",
        "CRITICAL",
    ] = "INFO"

    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ]
    )

    # PostgreSQL configuration

    database_dsn: SecretStr = Field(
        default=SecretStr(""),
        validation_alias="DATABASE_URL",
    )

    postgres_db: str = "twiggy_genie"
    postgres_user: str = "twiggy_user"
    postgres_password: SecretStr = SecretStr("")
    postgres_host: str = "127.0.0.1"

    postgres_port: int = Field(
        default=5433,
        ge=1,
        le=65535,
    )

    # JWT authentication settings

    jwt_secret_key: SecretStr = SecretStr("")
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60
    jwt_issuer: str = "twiggy-genie"
    jwt_audience: str = "twiggy-api"

    # LLM provider configuration

    llm_provider: Literal[
        "groq",
        "gemini",
    ] = "groq"

    groq_api_key: SecretStr = SecretStr("")
    gemini_api_key: SecretStr = SecretStr("")

    groq_model: str = ""
    gemini_model: str = ""

    llm_temperature: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
    )

    llm_timeout_seconds: int = Field(
        default=60,
        ge=5,
        le=180,
    )

    # Agent execution configuration

    agent_max_iterations: int = Field(
        default=10,
        ge=1,
        le=30,
    )

    # Remote MCP configuration

    mcp_server_url: str = ""
    mcp_public_host: str = ""

    @property
    def database_url(self) -> URL:
        dsn = self.database_dsn.get_secret_value().strip()

        if dsn:
            url = make_url(dsn)

            if url.get_backend_name() not in (
                "postgresql",
                "postgres",
            ):
                raise ValueError("PostgreSQL database required")

            return url.set(
                drivername="postgresql+psycopg"
            )

        return URL.create(
            drivername="postgresql+psycopg",
            username=self.postgres_user,
            password=(
                self.postgres_password
                .get_secret_value()
            ),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )

    @property
    def effective_mcp_server_url(self) -> str:
        if self.mcp_server_url.strip():
            return self.mcp_server_url.strip()

        return (
            f"http://127.0.0.1:{self.port}/mcp"
        )

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
