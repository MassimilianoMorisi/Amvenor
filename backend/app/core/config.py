from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import ClassVar, Final, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

REPO_ROOT: Final[Path] = Path(__file__).resolve().parents[3]


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class LogLevel(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class Settings(BaseSettings):
    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    app_name: str = Field(default="AMVENOR API", min_length=1)
    app_env: Environment = Environment.DEVELOPMENT
    log_level: LogLevel = LogLevel.INFO
    api_v1_prefix: str = Field(default="/api/v1", min_length=1)

    # PostgreSQL (required from environment / .env)
    postgres_host: str = Field(min_length=1)
    postgres_port: int = Field(ge=1, le=65535)
    postgres_user: str = Field(min_length=1)
    postgres_password: SecretStr
    postgres_db: str = Field(min_length=1)
    db_echo: bool = False

    @field_validator("app_name", "postgres_host", "postgres_user", "postgres_db")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        stripped: str = value.strip()
        if not stripped:
            raise ValueError("Value must not be blank.")
        return stripped

    @field_validator("api_v1_prefix")
    @classmethod
    def validate_api_prefix(cls, value: str) -> str:
        stripped: str = value.strip()
        if not stripped.startswith("/") or stripped == "/":
            raise ValueError("API prefix must start with '/' and cannot be '/'.")
        return stripped.rstrip("/")

    @model_validator(mode="after")
    def validate_settings(self) -> Settings:
        password_value: str = self.postgres_password.get_secret_value()
        if not password_value.strip():
            raise ValueError("POSTGRES_PASSWORD must not be blank.")
        if self.is_production and self.db_echo:
            raise ValueError("DB_ECHO must be disabled in production.")
        return self

    @property
    def is_production(self) -> bool:
        return self.app_env is Environment.PRODUCTION

    @property
    def database_url(self) -> URL:
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )

    @classmethod
    def from_env(cls) -> Self:
        return cls()  # pyright: ignore[reportCallIssue]


@lru_cache
def get_settings() -> Settings:
    return Settings.from_env()
