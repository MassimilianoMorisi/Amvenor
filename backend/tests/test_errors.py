from http import HTTPStatus
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response

from app.core.config import Settings
from app.core.errors import AppError
from app.main import create_app


def test_not_found_returns_standard_error_format(client: TestClient) -> None:
    response: Response = client.get("/api/v1/does-not-exist")
    body: dict[str, Any] = response.json()

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert "detail" not in body
    assert body == {
        "error": {
            "code": "not_found",
            "message": "Not Found",
        },
    }


def test_app_error_returns_custom_payload(test_settings: Settings) -> None:
    app: FastAPI = create_app(test_settings)

    @app.get("/test-app-error")
    def raise_app_error() -> None:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="resource_conflict",
            message="Resource already exists.",
            details={"field": "email"},
        )

    with TestClient(app) as client:
        response: Response = client.get("/test-app-error")
        body: dict[str, Any] = response.json()

    assert response.status_code == HTTPStatus.CONFLICT
    assert body == {
        "error": {
            "code": "resource_conflict",
            "message": "Resource already exists.",
            "details": {"field": "email"},
        },
    }


def test_validation_error_returns_structured_details(
    test_settings: Settings,
) -> None:
    app: FastAPI = create_app(test_settings)

    @app.get("/test-validation/{item_id}")
    def read_item(item_id: int) -> dict[str, int]:
        return {"item_id": item_id}

    with TestClient(app) as client:
        response: Response = client.get("/test-validation/not-a-number")
        body: dict[str, Any] = response.json()

    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    error: dict[str, Any] = body["error"]
    assert error["code"] == "validation_error"
    assert error["message"] == "Request validation failed."

    details: list[dict[str, Any]] = error["details"]
    assert len(details) == 1
    assert details[0]["field"] == "path.item_id"
    assert isinstance(details[0]["message"], str)
    assert isinstance(details[0]["type"], str)


def test_unexpected_error_returns_500_without_leaking_details(
    test_settings: Settings,
) -> None:
    app: FastAPI = create_app(test_settings)
    secret_detail: str = "internal-db-password-leak"

    @app.get("/test-unexpected-error")
    def raise_unexpected_error() -> None:
        raise RuntimeError(secret_detail)

    with TestClient(app, raise_server_exceptions=False) as client:
        response: Response = client.get("/test-unexpected-error")
        body: dict[str, Any] = response.json()

    assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
    assert body == {
        "error": {
            "code": "internal_server_error",
            "message": "An unexpected error occurred.",
        },
    }
    assert secret_detail not in response.text
