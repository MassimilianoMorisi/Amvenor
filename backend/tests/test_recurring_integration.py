import json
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
from app.models.recurring import RecurringOccurrence, RecurringRule
from app.models.user import User

pytestmark: Final[pytest.MarkDecorator] = pytest.mark.integration

STRONG_PASSWORD: Final[str] = "AmvenorStrongPass123!"


def _extract_csrf_cookie(response: Response, cookie_name: str) -> str:
    prefix: str = f"{cookie_name}="
    for header in response.headers.get_list("set-cookie"):
        if header.startswith(prefix):
            return header.split(";", maxsplit=1)[0].split("=", maxsplit=1)[1]
    raise AssertionError(f"Missing Set-Cookie header for {cookie_name!r}")


def _setup_user(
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
    headers: dict[str, str] = {
        "X-CSRF-Token": _extract_csrf_cookie(reg_res, settings.csrf_cookie_name),
    }
    if currency is not None:
        assert (
            client.patch(
                "/api/v1/users/me",
                headers=headers,
                json={"base_currency": currency},
            ).status_code
            == HTTPStatus.OK
        )
    return headers


def test_recurring_lifecycle_process_due_idempotency_and_skip_post_next(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client:
        assert client.get("/api/v1/recurring").status_code == HTTPStatus.UNAUTHORIZED

        headers: dict[str, str] = _setup_user(
            client,
            settings=integration_settings,
            email="recurring@example.com",
            currency="EUR",
        )

        bank_id: str = client.post(
            "/api/v1/accounts",
            headers=headers,
            json={
                "name": "Checking",
                "account_type": "bank",
                "opening_balance": "2000.00",
                "opening_balance_date": "2026-01-01",
            },
        ).json()["id"]
        savings_id: str = client.post(
            "/api/v1/accounts",
            headers=headers,
            json={
                "name": "Savings",
                "account_type": "bank",
                "opening_balance": "0.00",
            },
        ).json()["id"]

        categories: list[dict[str, Any]] = client.get("/api/v1/categories").json()
        rent_id: str = next(
            c["id"] for c in categories if c["name"] == "Rent & Mortgage"
        )
        salary_id: str = next(
            c["id"]
            for c in categories
            if c["name"] == "Salary" and c["parent_id"] is None
        )

        assert (
            client.post(
                "/api/v1/recurring",
                json={
                    "transaction_type": "expense",
                    "amount": "800.00",
                    "description": "Rent",
                    "account_id": bank_id,
                    "category_id": rent_id,
                    "frequency": "monthly",
                    "interval": 1,
                    "start_date": "2026-01-31",
                },
            ).status_code
            == HTTPStatus.FORBIDDEN
        )

        rent_rule_res: Response = client.post(
            "/api/v1/recurring",
            headers=headers,
            json={
                "transaction_type": "expense",
                "amount": "500.00",
                "description": "Monthly rent",
                "account_id": bank_id,
                "category_id": rent_id,
                "frequency": "monthly",
                "interval": 1,
                "start_date": "2026-01-31",
                "end_date": "2026-04-30",
            },
        )
        assert rent_rule_res.status_code == HTTPStatus.CREATED
        rent_rule_id: str = rent_rule_res.json()["id"]
        assert rent_rule_res.json()["next_run_date"] == "2026-01-31"

        transfer_rule_res: Response = client.post(
            "/api/v1/recurring",
            headers=headers,
            json={
                "transaction_type": "transfer",
                "amount": "100.00",
                "description": "Monthly savings",
                "account_id": bank_id,
                "destination_account_id": savings_id,
                "frequency": "monthly",
                "interval": 1,
                "start_date": "2026-03-01",
            },
        )
        assert transfer_rule_res.status_code == HTTPStatus.CREATED
        transfer_rule_id: str = transfer_rule_res.json()["id"]

        assert (
            client.delete(
                f"/api/v1/accounts/{savings_id}",
                headers=headers,
            ).status_code
            == HTTPStatus.CONFLICT
        )
        assert (
            client.delete(
                f"/api/v1/categories/{rent_id}",
                headers=headers,
            ).status_code
            == HTTPStatus.CONFLICT
        )

        list_res: dict[str, Any] = client.get(
            "/api/v1/recurring?as_of_date=2026-03-31",
        ).json()
        assert list_res["due_count"] == 2
        assert client.get("/api/v1/transactions").json() == []

        dash_res: dict[str, Any] = client.get(
            "/api/v1/dashboard/summary?month=2026-03",
        ).json()
        assert dash_res["due_recurring_count"] == 2
        assert dash_res["monthly_expense"] == "0.00"

        proc_res: Response = client.post(
            "/api/v1/recurring/process-due",
            headers=headers,
            json={"as_of_date": "2026-03-31"},
        )
        assert proc_res.status_code == HTTPStatus.OK
        proc_body: dict[str, Any] = proc_res.json()
        assert proc_body["posted_count"] == 4
        assert proc_body["failed_rules"] == []
        assert proc_body["has_more"] is False

        rent_dates: list[str] = [
            tx["transaction_date"]
            for tx in proc_body["transactions"]
            if tx["description"] == "Monthly rent"
        ]
        assert rent_dates == ["2026-01-31", "2026-02-28", "2026-03-31"]

        proc_again: dict[str, Any] = client.post(
            "/api/v1/recurring/process-due",
            headers=headers,
            json={"as_of_date": "2026-03-31"},
        ).json()
        assert proc_again["posted_count"] == 0

        assert client.get(f"/api/v1/accounts/{bank_id}").json()["balance"] == "400.00"
        assert (
            client.get(f"/api/v1/accounts/{savings_id}").json()["balance"] == "100.00"
        )

        post_next_res: Response = client.post(
            f"/api/v1/recurring/{rent_rule_id}/post-next",
            headers=headers,
        )
        assert post_next_res.status_code == HTTPStatus.CREATED
        post_next_body: dict[str, Any] = post_next_res.json()
        assert post_next_body["transaction"]["transaction_date"] == "2026-04-30"
        assert post_next_body["rule"]["next_run_date"] is None
        assert post_next_body["rule"]["occurrences_count"] == 4

        completed_res: Response = client.post(
            f"/api/v1/recurring/{rent_rule_id}/post-next",
            headers=headers,
        )
        assert completed_res.status_code == HTTPStatus.CONFLICT
        assert completed_res.json()["error"]["code"] == "recurring_rule_completed"

        skip_res: Response = client.post(
            f"/api/v1/recurring/{transfer_rule_id}/skip-next",
            headers=headers,
        )
        assert skip_res.status_code == HTTPStatus.OK
        assert skip_res.json()["next_run_date"] == "2026-05-01"
        assert skip_res.json()["last_occurrence_status"] == "skipped"
        assert (
            client.get(f"/api/v1/accounts/{savings_id}").json()["balance"] == "100.00"
        )

        pause_res: Response = client.patch(
            f"/api/v1/recurring/{transfer_rule_id}",
            headers=headers,
            json={"is_active": False, "amount": "150.00"},
        )
        assert pause_res.status_code == HTTPStatus.OK
        assert pause_res.json()["is_active"] is False
        assert pause_res.json()["amount"] == "150.00"
        assert (
            client.post(
                f"/api/v1/recurring/{transfer_rule_id}/post-next",
                headers=headers,
            ).status_code
            == HTTPStatus.CONFLICT
        )

        exported: dict[str, Any] = json.loads(
            client.get("/api/v1/export/data.json").text,
        )
        assert exported["schema_version"] == "1.5"
        assert len(exported["recurring_rules"]) == 2

        tx_count_before: int = len(client.get("/api/v1/transactions").json())
        assert tx_count_before == 5
        assert (
            client.delete(
                f"/api/v1/recurring/{rent_rule_id}",
                headers=headers,
            ).status_code
            == HTTPStatus.NO_CONTENT
        )
        assert len(client.get("/api/v1/transactions").json()) == 5

        assert (
            client.post(
                "/api/v1/recurring",
                headers=headers,
                json={
                    "transaction_type": "income",
                    "amount": "2500.00",
                    "description": "Salary",
                    "account_id": bank_id,
                    "category_id": salary_id,
                    "frequency": "monthly",
                    "interval": 1,
                    "start_date": "2026-12-27",
                },
            ).status_code
            == HTTPStatus.CREATED
        )


def test_recurring_archived_failure_handling_isolation_and_gdpr_cascade(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client_a, TestClient(app) as client_b:
        headers_a: dict[str, str] = _setup_user(
            client_a,
            settings=integration_settings,
            email="rec-a@example.com",
        )
        headers_b: dict[str, str] = _setup_user(
            client_b,
            settings=integration_settings,
            email="rec-b@example.com",
        )

        bank_a: str = client_a.post(
            "/api/v1/accounts",
            headers=headers_a,
            json={"name": "A Bank", "account_type": "bank"},
        ).json()["id"]
        cats_a: list[dict[str, Any]] = client_a.get("/api/v1/categories").json()
        groceries_a: str = next(c["id"] for c in cats_a if c["name"] == "Groceries")
        utilities_a: str = next(c["id"] for c in cats_a if c["name"] == "Utilities")

        bad_rule_id: str = client_a.post(
            "/api/v1/recurring",
            headers=headers_a,
            json={
                "transaction_type": "expense",
                "amount": "40.00",
                "description": "Archived cat bill",
                "account_id": bank_a,
                "category_id": utilities_a,
                "frequency": "monthly",
                "interval": 1,
                "start_date": "2026-12-01",
            },
        ).json()["id"]
        good_rule_id: str = client_a.post(
            "/api/v1/recurring",
            headers=headers_a,
            json={
                "transaction_type": "expense",
                "amount": "60.00",
                "description": "Valid grocery box",
                "account_id": bank_a,
                "category_id": groceries_a,
                "frequency": "monthly",
                "interval": 1,
                "start_date": "2026-12-01",
            },
        ).json()["id"]

        assert (
            client_a.patch(
                f"/api/v1/categories/{utilities_a}",
                headers=headers_a,
                json={"is_archived": True},
            ).status_code
            == HTTPStatus.OK
        )

        proc: dict[str, Any] = client_a.post(
            "/api/v1/recurring/process-due",
            headers=headers_a,
            json={"as_of_date": "2026-12-05"},
        ).json()
        assert proc["posted_count"] == 1
        assert proc["transactions"][0]["description"] == "Valid grocery box"
        assert len(proc["failed_rules"]) == 1
        assert proc["failed_rules"][0]["rule_id"] == bad_rule_id
        assert proc["failed_rules"][0]["code"] == "category_archived"

        assert client_b.get(f"/api/v1/recurring/{good_rule_id}").status_code == (
            HTTPStatus.NOT_FOUND
        )
        assert (
            client_b.post(
                f"/api/v1/recurring/{good_rule_id}/post-next",
                headers=headers_b,
            ).status_code
            == HTTPStatus.NOT_FOUND
        )
        assert (
            client_b.delete(
                f"/api/v1/recurring/{good_rule_id}",
                headers=headers_b,
            ).status_code
            == HTTPStatus.NOT_FOUND
        )

    with Session(clean_integration_db) as db:
        user_a: User | None = db.scalar(
            select(User).where(User.email == "rec-a@example.com"),
        )
        assert user_a is not None
        db.delete(user_a)
        db.commit()
        assert db.scalar(select(func.count(RecurringRule.id))) == 0
        assert db.scalar(select(func.count(RecurringOccurrence.id))) == 0
