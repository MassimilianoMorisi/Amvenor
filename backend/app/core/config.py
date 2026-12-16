from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Any, ClassVar, Final, Self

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


class CookieSameSite(StrEnum):
    LAX = "lax"
    STRICT = "strict"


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

    # Sessions & CSRF cookies
    session_cookie_name: str = Field(default="amvenor_session", min_length=1)
    csrf_cookie_name: str = Field(default="amvenor_csrf", min_length=1)
    session_ttl_hours: int = Field(default=168, ge=1, le=720)
    session_cookie_secure: bool = True
    session_cookie_same_site: CookieSameSite = CookieSameSite.LAX

    # Binary attachment storage (ADR-0008)
    attachments_storage_dir: Path = Field(
        default=REPO_ROOT / "backend" / "storage" / "attachments",
    )

    @field_validator("app_name", "postgres_host", "postgres_user", "postgres_db")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        stripped: str = value.strip()
        if not stripped:
            raise ValueError("Value must not be blank.")
        return stripped

    @field_validator("session_cookie_name", "csrf_cookie_name")
    @classmethod
    def validate_cookie_name(cls, value: str) -> str:
        stripped: str = value.strip()
        if not stripped or any(ch.isspace() for ch in stripped):
            raise ValueError("Cookie name must be non-blank without whitespace.")
        return stripped

    @field_validator("api_v1_prefix")
    @classmethod
    def validate_api_prefix(cls, value: str) -> str:
        stripped: str = value.strip()
        if not stripped.startswith("/") or stripped == "/":
            raise ValueError("API prefix must start with '/' and cannot be '/'.")
        return stripped.rstrip("/")

    @field_validator("attachments_storage_dir", mode="before")
    @classmethod
    def normalize_attachments_storage_dir(cls, value: object) -> Path:
        raw_path: Path
        if isinstance(value, Path):
            raw_path = value
        elif isinstance(value, str):
            stripped: str = value.strip()
            if not stripped:
                raise ValueError("ATTACHMENTS_STORAGE_DIR must not be blank.")
            raw_path = Path(stripped)
        else:
            raise ValueError("ATTACHMENTS_STORAGE_DIR must be a valid path.")

        if not raw_path.is_absolute():
            return (REPO_ROOT / raw_path).resolve()
        return raw_path.resolve()

    @model_validator(mode="after")
    def validate_settings(self) -> Settings:
        password_value: str = self.postgres_password.get_secret_value()
        if not password_value.strip():
            raise ValueError("POSTGRES_PASSWORD must not be blank.")
        if self.is_production and self.db_echo:
            raise ValueError("DB_ECHO must be disabled in production.")
        if self.is_production and not self.session_cookie_secure:
            raise ValueError("SESSION_COOKIE_SECURE must be enabled in production.")
        if self.session_cookie_name == self.csrf_cookie_name:
            raise ValueError(
                "SESSION_COOKIE_NAME and CSRF_COOKIE_NAME must be distinct.",
            )
        return self

    @property
    def is_production(self) -> bool:
        return self.app_env is Environment.PRODUCTION

    @property
    def session_ttl_seconds(self) -> int:
        return self.session_ttl_hours * 3600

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
        overrides: dict[str, Any] = {}
        return cls(**overrides)


@lru_cache
def get_settings() -> Settings:
    return Settings.from_env()
