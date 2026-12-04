from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Environment, LogLevel, Settings
from app.main import create_app


@pytest.fixture
def test_settings() -> Settings:
    return Settings.model_validate(
        {
            "app_env": Environment.TEST,
            "log_level": LogLevel.INFO,
        },
    )


@pytest.fixture
def client(test_settings: Settings) -> Iterator[TestClient]:
    app: FastAPI = create_app(test_settings)
    with TestClient(app) as test_client:
        yield test_client
