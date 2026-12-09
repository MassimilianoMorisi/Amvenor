from decimal import Decimal
from http import HTTPStatus
from typing import Any, Final

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.main import create_app
from app.models.ledger import JournalLine

pytestmark: Final[pytest.MarkDecorator] = pytest.mark.integration

STRONG_PASSWORD: Final[str] = "AmvenorStrongPass123!"


def _extract_csrf_cookie(response: Response, cookie_name: str) -> str:
    prefix: str = f"{cookie_name}="
    for header in response.headers.get_list("set-cookie"):
        if header.startswith(prefix):
            return header.split(";", maxsplit=1)[0].split("=", maxsplit=1)[1]
    raise AssertionError(f"Missing Set-Cookie header for {cookie_name!r}")


def _register_and_onboard(
    client: TestClient,
    *,
    settings: Settings,
    email: str,
    currency: str | None = "EUR",
) -> dict[str, str]:
    reg_res: Response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": STRONG_PASSWORD},
    )
    assert reg_res.status_code == HTTPStatus.CREATED
    csrf_headers: dict[str, str] = {
        "X-CSRF-Token": _extract_csrf_cookie(reg_res, settings.csrf_cookie_name),
    }
    if currency is not None:
        onboard_res: Response = client.patch(
            "/api/v1/users/me",
            headers=csrf_headers,
            json={"base_currency": currency},
        )
        assert onboard_res.status_code == HTTPStatus.OK
    return csrf_headers


def test_accounts_lifecycle_opening_balances_and_currency_lock(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client:
        headers: dict[str, str] = _register_and_onboard(
            client,
            settings=integration_settings,
            email="accounts@example.com",
            currency=None,
        )

        pre_onboard: Response = client.post(
            "/api/v1/accounts",
            headers=headers,
            json={"name": "Checking", "account_type": "bank"},
        )
        assert pre_onboard.status_code == HTTPStatus.CONFLICT
        assert pre_onboard.json()["error"]["code"] == "onboarding_required"

        assert (
            client.patch(
                "/api/v1/users/me",
                headers=headers,
                json={"base_currency": "EUR"},
            ).status_code
            == HTTPStatus.OK
        )

        assert (
            client.post(
                "/api/v1/accounts",
                json={"name": "Checking", "account_type": "bank"},
            ).status_code
            == HTTPStatus.FORBIDDEN
        )

        bad_precision: Response = client.post(
            "/api/v1/accounts",
            headers=headers,
            json={
                "name": "Checking",
                "account_type": "bank",
                "opening_balance": "100.123",
            },
        )
        assert bad_precision.status_code == HTTPStatus.UNPROCESSABLE_ENTITY

        bank_res: Response = client.post(
            "/api/v1/accounts",
            headers=headers,
            json={
                "name": "Main Bank",
                "account_type": "bank",
                "opening_balance": "1250.50",
                "opening_balance_date": "2026-12-01",
            },
        )
        assert bank_res.status_code == HTTPStatus.CREATED
        bank: dict[str, Any] = bank_res.json()
        assert bank["balance"] == "1250.50"
        assert bank["currency"] == "EUR"

        card_res: Response = client.post(
            "/api/v1/accounts",
            headers=headers,
            json={
                "name": "Visa",
                "account_type": "credit_card",
                "opening_balance": "-320.00",
                "opening_balance_date": "2026-12-01",
            },
        )
        assert card_res.status_code == HTTPStatus.CREATED
        assert card_res.json()["balance"] == "-320.00"

        cash_res: Response = client.post(
            "/api/v1/accounts",
            headers=headers,
            json={"name": "Cash", "account_type": "cash", "opening_balance": "0"},
        )
        assert cash_res.status_code == HTTPStatus.CREATED
        cash_id: str = cash_res.json()["id"]
        assert cash_res.json()["balance"] == "0.00"

        lock_res: Response = client.patch(
            "/api/v1/users/me",
            headers=headers,
            json={"base_currency": "USD"},
        )
        assert lock_res.status_code == HTTPStatus.CONFLICT
        assert lock_res.json()["error"]["code"] == "base_currency_locked"

        list_res: Response = client.get("/api/v1/accounts")
        assert list_res.status_code == HTTPStatus.OK
        listed: list[dict[str, Any]] = list_res.json()
        assert len(listed) == 3
        assert {item["account_type"] for item in listed} == {
            "bank",
            "credit_card",
            "cash",
        }

        del_bank: Response = client.delete(
            f"/api/v1/accounts/{bank['id']}",
            headers=headers,
        )
        assert del_bank.status_code == HTTPStatus.CONFLICT
        assert del_bank.json()["error"]["code"] == "account_in_use"

        archive_bank: Response = client.patch(
            f"/api/v1/accounts/{bank['id']}",
            headers=headers,
            json={"name": "Old Bank", "is_archived": True},
        )
        assert archive_bank.status_code == HTTPStatus.OK
        assert archive_bank.json()["name"] == "Old Bank"
        assert archive_bank.json()["is_archived"] is True

        assert len(client.get("/api/v1/accounts").json()) == 2
        assert len(client.get("/api/v1/accounts?include_archived=true").json()) == 3

        assert (
            client.delete(
                f"/api/v1/accounts/{cash_id}",
                headers=headers,
            ).status_code
            == HTTPStatus.NO_CONTENT
        )

    with Session(clean_integration_db) as db:
        total_sum: Decimal | None = db.scalar(select(func.sum(JournalLine.amount)))
        assert total_sum == Decimal("0")


def test_categories_two_level_rules_and_isolation(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client_a, TestClient(app) as client_b:
        headers_a: dict[str, str] = _register_and_onboard(
            client_a,
            settings=integration_settings,
            email="cata@example.com",
        )
        headers_b: dict[str, str] = _register_and_onboard(
            client_b,
            settings=integration_settings,
            email="catb@example.com",
        )

        parent_res: Response = client_a.post(
            "/api/v1/categories",
            headers=headers_a,
            json={"name": "Pets", "kind": "expense"},
        )
        assert parent_res.status_code == HTTPStatus.CREATED
        parent_id: str = parent_res.json()["id"]

        dup_res: Response = client_a.post(
            "/api/v1/categories",
            headers=headers_a,
            json={"name": "pets", "kind": "expense"},
        )
        assert dup_res.status_code == HTTPStatus.CONFLICT

        wrong_kind: Response = client_a.post(
            "/api/v1/categories",
            headers=headers_a,
            json={"name": "Pet Bonus", "kind": "income", "parent_id": parent_id},
        )
        assert wrong_kind.status_code == HTTPStatus.UNPROCESSABLE_ENTITY

        child_res: Response = client_a.post(
            "/api/v1/categories",
            headers=headers_a,
            json={"name": "Vet", "kind": "expense", "parent_id": parent_id},
        )
        assert child_res.status_code == HTTPStatus.CREATED
        child_id: str = child_res.json()["id"]

        depth3_res: Response = client_a.post(
            "/api/v1/categories",
            headers=headers_a,
            json={"name": "Vaccines", "kind": "expense", "parent_id": child_id},
        )
        assert depth3_res.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
        assert depth3_res.json()["error"]["code"] == "max_category_depth_exceeded"

        del_parent: Response = client_a.delete(
            f"/api/v1/categories/{parent_id}",
            headers=headers_a,
        )
        assert del_parent.status_code == HTTPStatus.CONFLICT

        assert (
            client_b.get(f"/api/v1/categories/{parent_id}").status_code
            == HTTPStatus.NOT_FOUND
        )
        assert (
            client_b.post(
                "/api/v1/categories",
                headers=headers_b,
                json={"name": "Hijack", "kind": "expense", "parent_id": parent_id},
            ).status_code
            == HTTPStatus.NOT_FOUND
        )

        promote_res: Response = client_a.patch(
            f"/api/v1/categories/{child_id}",
            headers=headers_a,
            json={"parent_id": None},
        )
        assert promote_res.status_code == HTTPStatus.OK
        assert promote_res.json()["parent_id"] is None

        assert (
            client_a.delete(
                f"/api/v1/categories/{parent_id}",
                headers=headers_a,
            ).status_code
            == HTTPStatus.NO_CONTENT
        )
