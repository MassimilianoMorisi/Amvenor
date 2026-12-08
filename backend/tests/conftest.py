from collections.abc import Iterator
from typing import Final

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Environment, LogLevel, Settings
from app.main import create_app

BASE_TEST_DB_CONFIG: Final[dict[str, object]] = {
    "postgres_host": "127.0.0.1",
    "postgres_port": 5432,
    "postgres_user": "test_user",
    "postgres_password": "test-only-password",
    "postgres_db": "test_db",
}


@pytest.fixture
def test_settings() -> Settings:
    payload: dict[str, object] = {
        **BASE_TEST_DB_CONFIG,
        "app_env": Environment.TEST,
        "log_level": LogLevel.INFO,
        "session_cookie_secure": False,
    }
    return Settings.model_validate(payload)


@pytest.fixture
def client(test_settings: Settings) -> Iterator[TestClient]:
    app: FastAPI = create_app(test_settings)
    with TestClient(app) as test_client:
        yield test_client
