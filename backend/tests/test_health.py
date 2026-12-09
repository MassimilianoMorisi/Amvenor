from collections.abc import Iterator
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy.exc import OperationalError

from app.core.config import Environment, Settings
from app.db.session import get_db
from app.main import create_app


class _FakeResult:
    def scalar_one(self) -> int:
        return 1


class _FakeSession:
    def execute(self, statement: object) -> _FakeResult:
        return _FakeResult()


class _FailingSession:
    def __init__(self, detail: str) -> None:
        self.detail: str = detail

    def execute(self, statement: object) -> object:
        raise OperationalError("SELECT 1", None, RuntimeError(self.detail))


def test_health_returns_ok_in_test_environment(client: TestClient) -> None:
    response: Response = client.get("/api/v1/health")
    body: dict[str, Any] = response.json()

    assert response.status_code == HTTPStatus.OK
    assert body == {
        "status": "ok",
        "service": "AMVENOR API",
        "environment": "test",
    }


def test_docs_enabled_in_non_production(client: TestClient) -> None:
    docs_response: Response = client.get("/docs")
    openapi_response: Response = client.get("/openapi.json")

    assert docs_response.status_code == HTTPStatus.OK
    assert openapi_response.status_code == HTTPStatus.OK


def test_production_disables_docs_and_reports_environment() -> None:
    prod_settings: Settings = Settings.model_validate(
        {
            "app_env": Environment.PRODUCTION,
            "postgres_host": "127.0.0.1",
            "postgres_port": 5432,
            "postgres_user": "test_user",
            "postgres_password": "prod-test-password",
            "postgres_db": "test_db",
            "db_echo": False,
            "session_cookie_secure": True,
        },
    )
    prod_app: FastAPI = create_app(prod_settings)

    with TestClient(prod_app) as prod_client:
        health_response: Response = prod_client.get("/api/v1/health")
        health_body: dict[str, Any] = health_response.json()

        assert health_response.status_code == HTTPStatus.OK
        assert health_body == {
            "status": "ok",
            "service": "AMVENOR API",
            "environment": "production",
        }

        hidden_paths: tuple[str, ...] = ("/docs", "/redoc", "/openapi.json")
        for path in hidden_paths:
            response: Response = prod_client.get(path)
            body: dict[str, Any] = response.json()

            assert response.status_code == HTTPStatus.NOT_FOUND
            assert body == {
                "error": {
                    "code": "not_found",
                    "message": "Not Found",
                },
            }


def test_readiness_returns_ok_when_database_is_reachable(
    test_settings: Settings,
) -> None:
    app: FastAPI = create_app(test_settings)

    def override_get_db() -> Iterator[_FakeSession]:
        yield _FakeSession()

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        response: Response = test_client.get("/api/v1/health/ready")
        body: dict[str, Any] = response.json()

    assert response.status_code == HTTPStatus.OK
    assert body == {
        "status": "ok",
        "service": "AMVENOR API",
        "environment": "test",
        "database": "ok",
    }


def test_readiness_returns_503_without_leaking_details_when_database_fails(
    test_settings: Settings,
) -> None:
    app: FastAPI = create_app(test_settings)
    secret_detail: str = "sensitive-postgres-host-and-password"

    def override_get_db() -> Iterator[_FailingSession]:
        yield _FailingSession(secret_detail)

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        response: Response = test_client.get("/api/v1/health/ready")
        body: dict[str, Any] = response.json()

    assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
    assert body == {
        "error": {
            "code": "database_unavailable",
            "message": "Database connection is unavailable.",
        },
    }
    assert secret_detail not in response.text
