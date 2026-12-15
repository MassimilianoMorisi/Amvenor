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
from app.models.budget import Budget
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


def test_budgets_guards_validation_and_base_currency_lock(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client:
        assert client.get("/api/v1/budgets").status_code == HTTPStatus.UNAUTHORIZED

        headers: dict[str, str] = _setup_user(
            client,
            settings=integration_settings,
            email="budget-guard@example.com",
            currency=None,
        )

        pre_onboard: Response = client.get("/api/v1/budgets")
        assert pre_onboard.status_code == HTTPStatus.CONFLICT
        assert pre_onboard.json()["error"]["code"] == "onboarding_required"

        assert (
            client.patch(
                "/api/v1/users/me",
                headers=headers,
                json={"base_currency": "JPY"},
            ).status_code
            == HTTPStatus.OK
        )

        categories: list[dict[str, Any]] = client.get("/api/v1/categories").json()
        salary_id: str = next(
            c["id"]
            for c in categories
            if c["name"] == "Salary" and c["parent_id"] is None
        )
        groceries_id: str = next(
            c["id"] for c in categories if c["name"] == "Groceries"
        )

        assert (
            client.post(
                "/api/v1/budgets",
                json={
                    "category_id": groceries_id,
                    "month": "2026-12",
                    "amount": "50000",
                },
            ).status_code
            == HTTPStatus.FORBIDDEN
        )

        income_res: Response = client.post(
            "/api/v1/budgets",
            headers=headers,
            json={"category_id": salary_id, "month": "2026-12", "amount": "50000"},
        )
        assert income_res.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
        assert income_res.json()["error"]["code"] == "category_kind_mismatch"

        for bad_amount in ("0", "-100", "50000.5"):
            bad_res: Response = client.post(
                "/api/v1/budgets",
                headers=headers,
                json={
                    "category_id": groceries_id,
                    "month": "2026-12",
                    "amount": bad_amount,
                },
            )
            assert bad_res.status_code == HTTPStatus.UNPROCESSABLE_ENTITY

        assert (
            client.get("/api/v1/budgets?month=2026-13").status_code
            == HTTPStatus.UNPROCESSABLE_ENTITY
        )

        created_res: Response = client.post(
            "/api/v1/budgets",
            headers=headers,
            json={
                "category_id": groceries_id,
                "month": "2026-12",
                "amount": "40000",
            },
        )
        assert created_res.status_code == HTTPStatus.CREATED
        created: dict[str, Any] = created_res.json()
        assert created["limit_amount"] == "40000"
        assert created["spent_amount"] == "0"
        assert created["remaining_amount"] == "40000"
        assert created["percent_used"] == "0.0"
        assert created["status"] == "on_track"

        dup_res: Response = client.post(
            "/api/v1/budgets",
            headers=headers,
            json={
                "category_id": groceries_id,
                "month": "2026-12",
                "amount": "45000",
            },
        )
        assert dup_res.status_code == HTTPStatus.CONFLICT
        assert dup_res.json()["error"]["code"] == "budget_already_exists"

        lock_res: Response = client.patch(
            "/api/v1/users/me",
            headers=headers,
            json={"base_currency": "EUR"},
        )
        assert lock_res.status_code == HTTPStatus.CONFLICT
        assert lock_res.json()["error"]["code"] == "base_currency_locked"

        del_cat_res: Response = client.delete(
            f"/api/v1/categories/{groceries_id}",
            headers=headers,
        )
        assert del_cat_res.status_code == HTTPStatus.CONFLICT
        assert del_cat_res.json()["error"]["code"] == "category_in_use"


def test_budgets_parent_rollup_splits_no_double_count_and_dashboard_export(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client:
        headers: dict[str, str] = _setup_user(
            client,
            settings=integration_settings,
            email="budget-rollup@example.com",
            currency="EUR",
        )

        bank_id: str = client.post(
            "/api/v1/accounts",
            headers=headers,
            json={
                "name": "Checking",
                "account_type": "bank",
                "opening_balance": "2000.00",
                "opening_balance_date": "2026-12-01",
            },
        ).json()["id"]

        categories: list[dict[str, Any]] = client.get("/api/v1/categories").json()
        food_parent_id: str = next(
            c["id"]
            for c in categories
            if c["name"] == "Food & Dining" and c["parent_id"] is None
        )
        groceries_id: str = next(
            c["id"] for c in categories if c["name"] == "Groceries"
        )
        restaurants_id: str = next(
            c["id"] for c in categories if c["name"] == "Restaurants"
        )
        home_goods_id: str = next(
            c["id"] for c in categories if c["name"] == "Home Goods"
        )

        food_budget_id: str = client.post(
            "/api/v1/budgets",
            headers=headers,
            json={
                "category_id": food_parent_id,
                "month": "2026-12",
                "amount": "300.00",
            },
        ).json()["id"]
        groceries_budget_id: str = client.post(
            "/api/v1/budgets",
            headers=headers,
            json={
                "category_id": groceries_id,
                "month": "2026-12",
                "amount": "150.00",
            },
        ).json()["id"]
        home_budget_id: str = client.post(
            "/api/v1/budgets",
            headers=headers,
            json={
                "category_id": home_goods_id,
                "month": "2026-12",
                "amount": "100.00",
            },
        ).json()["id"]

        split_tx_id: str = client.post(
            "/api/v1/transactions",
            headers=headers,
            json={
                "transaction_type": "expense",
                "transaction_date": "2026-12-05",
                "amount": "250.00",
                "description": "Superstore",
                "account_id": bank_id,
                "splits": [
                    {"category_id": groceries_id, "amount": "130.00"},
                    {"category_id": home_goods_id, "amount": "120.00"},
                ],
            },
        ).json()["id"]

        assert (
            client.post(
                "/api/v1/transactions",
                headers=headers,
                json={
                    "transaction_type": "expense",
                    "transaction_date": "2026-12-06",
                    "amount": "50.00",
                    "description": "Dinner",
                    "account_id": bank_id,
                    "category_id": restaurants_id,
                },
            ).status_code
            == HTTPStatus.CREATED
        )

        # Check monthly budgets:
        # Food & Dining (parent): limit 300.00, spent 180.00 (130+50), 60.0%, on_track
        # Groceries (child):      limit 150.00, spent 130.00, 86.7%, warning
        # Home Goods:             limit 100.00, spent 120.00, 120.0%, over_budget
        # Totals (no double-count of Groceries): budgeted = 400.00, spent = 300.00
        monthly: dict[str, Any] = client.get("/api/v1/budgets?month=2026-12").json()
        assert monthly["total_budgeted"] == "400.00"
        assert monthly["total_spent"] == "300.00"
        assert monthly["total_remaining"] == "100.00"
        assert monthly["percent_used"] == "75.0"
        assert monthly["over_budget_count"] == 1

        by_id: dict[str, dict[str, Any]] = {
            item["id"]: item for item in monthly["budgets"]
        }
        assert by_id[food_budget_id]["spent_amount"] == "180.00"
        assert by_id[food_budget_id]["status"] == "on_track"
        assert by_id[food_budget_id]["is_parent_category"] is True

        assert by_id[groceries_budget_id]["spent_amount"] == "130.00"
        assert by_id[groceries_budget_id]["percent_used"] == "86.7"
        assert by_id[groceries_budget_id]["status"] == "warning"

        assert by_id[home_budget_id]["spent_amount"] == "120.00"
        assert by_id[home_budget_id]["remaining_amount"] == "-20.00"
        assert by_id[home_budget_id]["percent_used"] == "120.0"
        assert by_id[home_budget_id]["status"] == "over_budget"

        dash: dict[str, Any] = client.get(
            "/api/v1/dashboard/summary?month=2026-12",
        ).json()
        assert dash["budget_summary"]["total_budgeted"] == "400.00"
        assert dash["budget_summary"]["total_spent"] == "300.00"
        assert dash["budget_summary"]["over_budget_count"] == 1
        assert len(dash["budget_summary"]["items"]) == 3

        exported: dict[str, Any] = json.loads(
            client.get("/api/v1/export/data.json").text,
        )
        assert exported["schema_version"] == "1.4"
        assert len(exported["budgets"]) == 3

        patched: dict[str, Any] = client.patch(
            f"/api/v1/budgets/{home_budget_id}",
            headers=headers,
            json={"amount": "150.00"},
        ).json()
        assert patched["limit_amount"] == "150.00"
        assert patched["percent_used"] == "80.0"
        assert patched["status"] == "warning"

        assert (
            client.delete(
                f"/api/v1/transactions/{split_tx_id}",
                headers=headers,
            ).status_code
            == HTTPStatus.NO_CONTENT
        )
        after_rev: dict[str, Any] = client.get(
            "/api/v1/budgets?month=2026-12",
        ).json()
        assert after_rev["total_spent"] == "50.00"

        assert (
            client.delete(
                f"/api/v1/budgets/{groceries_budget_id}",
                headers=headers,
            ).status_code
            == HTTPStatus.NO_CONTENT
        )
        assert len(client.get("/api/v1/budgets?month=2026-12").json()["budgets"]) == 2


def test_copy_previous_budgets_isolation_and_gdpr_cascade(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client_a, TestClient(app) as client_b:
        headers_a: dict[str, str] = _setup_user(
            client_a,
            settings=integration_settings,
            email="budget-a@example.com",
        )
        headers_b: dict[str, str] = _setup_user(
            client_b,
            settings=integration_settings,
            email="budget-b@example.com",
        )

        cats_a: list[dict[str, Any]] = client_a.get("/api/v1/categories").json()
        groceries_a: str = next(c["id"] for c in cats_a if c["name"] == "Groceries")
        utilities_a: str = next(c["id"] for c in cats_a if c["name"] == "Utilities")
        home_a: str = next(c["id"] for c in cats_a if c["name"] == "Home Goods")

        b1_id: str = client_a.post(
            "/api/v1/budgets",
            headers=headers_a,
            json={"category_id": groceries_a, "month": "2026-12", "amount": "200.00"},
        ).json()["id"]
        assert (
            client_a.post(
                "/api/v1/budgets",
                headers=headers_a,
                json={
                    "category_id": utilities_a,
                    "month": "2026-12",
                    "amount": "120.00",
                },
            ).status_code
            == HTTPStatus.CREATED
        )
        assert (
            client_a.post(
                "/api/v1/budgets",
                headers=headers_a,
                json={"category_id": home_a, "month": "2026-12", "amount": "80.00"},
            ).status_code
            == HTTPStatus.CREATED
        )

        assert (
            client_a.post(
                "/api/v1/budgets",
                headers=headers_a,
                json={
                    "category_id": groceries_a,
                    "month": "2027-01",
                    "amount": "250.00",
                },
            ).status_code
            == HTTPStatus.CREATED
        )
        assert (
            client_a.patch(
                f"/api/v1/categories/{home_a}",
                headers=headers_a,
                json={"is_archived": True},
            ).status_code
            == HTTPStatus.OK
        )

        copy_res: Response = client_a.post(
            "/api/v1/budgets/copy-previous",
            headers=headers_a,
            json={"target_month": "2027-01"},
        )
        assert copy_res.status_code == HTTPStatus.OK
        assert copy_res.json() == {
            "source_month": "2026-12",
            "target_month": "2027-01",
            "created_count": 1,
            "skipped_count": 2,
        }

        assert client_b.get("/api/v1/budgets?month=2026-12").json()["budgets"] == []
        assert (
            client_b.patch(
                f"/api/v1/budgets/{b1_id}",
                headers=headers_b,
                json={"amount": "999.00"},
            ).status_code
            == HTTPStatus.NOT_FOUND
        )
        assert (
            client_b.delete(
                f"/api/v1/budgets/{b1_id}",
                headers=headers_b,
            ).status_code
            == HTTPStatus.NOT_FOUND
        )

    with Session(clean_integration_db) as db:
        user_a: User | None = db.scalar(
            select(User).where(User.email == "budget-a@example.com"),
        )
        assert user_a is not None
        db.delete(user_a)
        db.commit()
        assert db.scalar(select(func.count(Budget.id))) == 0
