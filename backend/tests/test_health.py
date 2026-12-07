from http import HTTPStatus
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response

from app.core.config import Environment, Settings
from app.main import create_app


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
