import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import ClassVar, Final

import pytest
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import text
from sqlalchemy.engine import Engine

from alembic import command
from app.core.config import (
    REPO_ROOT,
    Environment,
    LogLevel,
    Settings,
    get_settings,
)
from app.db.session import create_db_engine
from app.main import create_app

BACKEND_ROOT: Final[Path] = Path(__file__).resolve().parents[1]
BASE_TEST_DB_CONFIG: Final[dict[str, object]] = {
    "postgres_host": "127.0.0.1",
    "postgres_port": 5432,
    "postgres_user": "test_user",
    "postgres_password": "test-only-password",
    "postgres_db": "test_db",
}


class IntegrationTestDBConfig(BaseSettings):
    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    postgres_test_db: str = Field(default="amvenor_test", min_length=1)

    @field_validator("postgres_test_db")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        stripped: str = value.strip()
        if not stripped:
            raise ValueError("POSTGRES_TEST_DB must not be blank.")
        return stripped


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    payload: dict[str, object] = {
        **BASE_TEST_DB_CONFIG,
        "app_env": Environment.TEST,
        "log_level": LogLevel.INFO,
        "session_cookie_secure": False,
        "attachments_storage_dir": tmp_path / "attachments",
    }
    return Settings.model_validate(payload)


@pytest.fixture
def client(test_settings: Settings) -> Iterator[TestClient]:
    app: FastAPI = create_app(test_settings)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def integration_settings(tmp_path_factory: pytest.TempPathFactory) -> Settings:
    base_settings: Settings = get_settings()
    test_db_config: IntegrationTestDBConfig = IntegrationTestDBConfig()
    test_db_name: str = test_db_config.postgres_test_db

    if test_db_name == base_settings.postgres_db:
        raise RuntimeError(
            "Refusing to run integration tests against POSTGRES_DB "
            f"({base_settings.postgres_db!r}). "
            "Set POSTGRES_TEST_DB to an isolated test database.",
        )

    attachments_dir: Path = tmp_path_factory.mktemp("amvenor_attachments")
    return base_settings.model_copy(
        update={
            "app_env": Environment.TEST,
            "log_level": LogLevel.INFO,
            "postgres_db": test_db_name,
            "db_echo": False,
            "session_cookie_secure": False,
            "attachments_storage_dir": attachments_dir,
        },
    )


@pytest.fixture(scope="session")
def migrated_integration_engine(
    integration_settings: Settings,
) -> Iterator[Engine]:
    engine: Engine = create_db_engine(integration_settings)
    alembic_ini_path: Path = BACKEND_ROOT / "alembic.ini"
    alembic_config: Config = Config(str(alembic_ini_path))

    try:
        with engine.begin() as connection:
            alembic_config.attributes["connection"] = connection
            command.upgrade(alembic_config, "head")
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def clean_integration_db(
    migrated_integration_engine: Engine,
    integration_settings: Settings,
) -> Iterator[Engine]:
    truncate_sql: str = (
        "TRUNCATE TABLE transaction_attachments, savings_goal_contributions, "
        "savings_goals, recurring_occurrences, recurring_rules, budgets, "
        "journal_lines, journal_entries, categories, accounts, "
        "user_sessions, users RESTART IDENTITY CASCADE"
    )
    attachments_dir: Path = integration_settings.attachments_storage_dir
    shutil.rmtree(attachments_dir, ignore_errors=True)
    attachments_dir.mkdir(parents=True, exist_ok=True)
    with migrated_integration_engine.begin() as connection:
        connection.execute(text(truncate_sql))
    try:
        yield migrated_integration_engine
    finally:
        shutil.rmtree(attachments_dir, ignore_errors=True)
        attachments_dir.mkdir(parents=True, exist_ok=True)
        with migrated_integration_engine.begin() as connection:
            connection.execute(text(truncate_sql))
