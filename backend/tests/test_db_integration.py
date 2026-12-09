from http import HTTPStatus
from typing import Annotated, Final

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.session import create_db_engine, get_db
from app.main import create_app

pytestmark: Final[pytest.MarkDecorator] = pytest.mark.integration


def test_postgres_engine_connects_to_isolated_test_database(
    integration_settings: Settings,
) -> None:
    engine: Engine = create_db_engine(integration_settings)
    try:
        with engine.connect() as connection:
            ping_value: int = connection.execute(text("SELECT 1")).scalar_one()
            current_db: str = connection.execute(
                text("SELECT current_database()"),
            ).scalar_one()
    finally:
        engine.dispose()

    assert ping_value == 1
    assert current_db == integration_settings.postgres_db


def test_get_db_dependency_yields_active_session_and_closes_on_exit(
    integration_settings: Settings,
) -> None:
    app: FastAPI = create_app(integration_settings)
    captured_sessions: list[Session] = []

    @app.get("/_test-db-session")
    def read_db_session(
        db: Annotated[Session, Depends(get_db)],
    ) -> dict[str, object]:
        captured_sessions.append(db)
        db_name: str = db.execute(text("SELECT current_database()")).scalar_one()
        in_transaction: bool = db.in_transaction()
        return {
            "database": db_name,
            "in_transaction": in_transaction,
        }

    with TestClient(app) as test_client:
        response: Response = test_client.get("/_test-db-session")
        body: dict[str, object] = response.json()

    assert response.status_code == HTTPStatus.OK
    assert body == {
        "database": integration_settings.postgres_db,
        "in_transaction": True,
    }
    assert len(captured_sessions) == 1
    assert captured_sessions[0].in_transaction() is False


def test_readiness_endpoint_returns_200_against_real_postgres(
    integration_settings: Settings,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as test_client:
        response: Response = test_client.get("/api/v1/health/ready")
        body: dict[str, object] = response.json()

    assert response.status_code == HTTPStatus.OK
    assert body == {
        "status": "ok",
        "service": "AMVENOR API",
        "environment": "test",
        "database": "ok",
    }


def test_readiness_endpoint_returns_503_when_database_is_unreachable(
    integration_settings: Settings,
) -> None:
    missing_db_name: str = "amvenor_nonexistent_test_db"
    broken_settings: Settings = integration_settings.model_copy(
        update={"postgres_db": missing_db_name},
    )
    password: str = broken_settings.postgres_password.get_secret_value()
    app: FastAPI = create_app(broken_settings)

    with TestClient(app) as test_client:
        response: Response = test_client.get("/api/v1/health/ready")
        body: dict[str, object] = response.json()

    assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
    assert body == {
        "error": {
            "code": "database_unavailable",
            "message": "Database connection is unavailable.",
        },
    }
    assert missing_db_name not in response.text
    assert password not in response.text
