from http import HTTPStatus
from typing import Any, Final

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy.engine import Engine

from app.core.config import Settings
from app.main import create_app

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
        onboard_res: Response = client.patch(
            "/api/v1/users/me",
            headers=headers,
            json={"base_currency": currency},
        )
        assert onboard_res.status_code == HTTPStatus.OK
    return headers


def test_dashboard_auth_onboarding_and_month_validation(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client:
        assert (
            client.get("/api/v1/dashboard/summary").status_code
            == HTTPStatus.UNAUTHORIZED
        )

        headers: dict[str, str] = _setup_user(
            client,
            settings=integration_settings,
            email="dash-guard@example.com",
            currency=None,
        )

        pre_onboard: Response = client.get("/api/v1/dashboard/summary")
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

        for bad_month in ("2026-13", "2026-00", "2026-1", "invalid"):
            bad_res: Response = client.get(
                f"/api/v1/dashboard/summary?month={bad_month}",
            )
            assert bad_res.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
            assert bad_res.json()["error"]["code"] == "validation_error"

        empty_res: Response = client.get("/api/v1/dashboard/summary?month=2026-12")
        assert empty_res.status_code == HTTPStatus.OK
        empty_body: dict[str, Any] = empty_res.json()
        assert empty_body["month"] == "2026-12"
        assert empty_body["period_start"] == "2026-12-01"
        assert empty_body["period_end"] == "2026-12-31"
        assert empty_body["currency"] == "EUR"
        assert empty_body["monthly_income"] == "0.00"
        assert empty_body["monthly_expense"] == "0.00"
        assert empty_body["net_cashflow"] == "0.00"
        assert empty_body["total_balance"] == "0.00"
        assert empty_body["accounts"] == []
        assert empty_body["expense_by_category"] == []
        assert empty_body["recent_transactions"] == []


def test_dashboard_summary_excludes_opening_balances_transfers_and_tracks_reversals(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client:
        headers: dict[str, str] = _setup_user(
            client,
            settings=integration_settings,
            email="dash-math@example.com",
            currency="EUR",
        )

        bank_id: str = client.post(
            "/api/v1/accounts",
            headers=headers,
            json={
                "name": "Checking",
                "account_type": "bank",
                "opening_balance": "1000.00",
                "opening_balance_date": "2026-12-01",
            },
        ).json()["id"]
        card_id: str = client.post(
            "/api/v1/accounts",
            headers=headers,
            json={
                "name": "Credit Card",
                "account_type": "credit_card",
                "opening_balance": "-200.00",
                "opening_balance_date": "2026-12-01",
            },
        ).json()["id"]

        categories: list[dict[str, Any]] = client.get("/api/v1/categories").json()
        salary_id: str = next(
            c["id"]
            for c in categories
            if c["name"] == "Salary" and c["parent_id"] is None
        )
        groceries_id: str = next(
            c["id"] for c in categories if c["name"] == "Groceries"
        )
        utilities_id: str = next(
            c["id"] for c in categories if c["name"] == "Utilities"
        )

        # Previous month expense (November 2026)
        nov_tx_id: str = client.post(
            "/api/v1/transactions",
            headers=headers,
            json={
                "transaction_type": "expense",
                "transaction_date": "2026-11-28",
                "amount": "50.00",
                "description": "November groceries",
                "account_id": bank_id,
                "category_id": groceries_id,
            },
        ).json()["id"]

        # December income
        assert (
            client.post(
                "/api/v1/transactions",
                headers=headers,
                json={
                    "transaction_type": "income",
                    "transaction_date": "2026-12-02",
                    "amount": "2500.00",
                    "description": "Salary",
                    "account_id": bank_id,
                    "category_id": salary_id,
                },
            ).status_code
            == HTTPStatus.CREATED
        )

        # December expenses
        assert (
            client.post(
                "/api/v1/transactions",
                headers=headers,
                json={
                    "transaction_type": "expense",
                    "transaction_date": "2026-12-03",
                    "amount": "85.40",
                    "description": "Weekly groceries",
                    "account_id": card_id,
                    "category_id": groceries_id,
                },
            ).status_code
            == HTTPStatus.CREATED
        )
        utilities_tx_id: str = client.post(
            "/api/v1/transactions",
            headers=headers,
            json={
                "transaction_type": "expense",
                "transaction_date": "2026-12-04",
                "amount": "120.00",
                "description": "Electricity bill",
                "account_id": bank_id,
                "category_id": utilities_id,
            },
        ).json()["id"]

        # December transfer (credit card payment) — excluded from income/expense
        assert (
            client.post(
                "/api/v1/transactions",
                headers=headers,
                json={
                    "transaction_type": "transfer",
                    "transaction_date": "2026-12-05",
                    "amount": "285.40",
                    "description": "Card payment",
                    "account_id": bank_id,
                    "destination_account_id": card_id,
                },
            ).status_code
            == HTTPStatus.CREATED
        )

        dec_res: Response = client.get("/api/v1/dashboard/summary?month=2026-12")
        assert dec_res.status_code == HTTPStatus.OK
        dec: dict[str, Any] = dec_res.json()

        assert dec["monthly_income"] == "2500.00"
        assert dec["monthly_expense"] == "205.40"
        assert dec["net_cashflow"] == "2294.60"
        assert dec["total_balance"] == "3044.60"
        assert len(dec["accounts"]) == 2
        assert len(dec["recent_transactions"]) == 4
        assert [item["category_name"] for item in dec["expense_by_category"]] == [
            "Utilities",
            "Groceries",
        ]
        assert dec["expense_by_category"][0]["parent_category_name"] == "Housing"
        assert dec["expense_by_category"][0]["amount"] == "120.00"
        assert dec["expense_by_category"][1]["parent_category_name"] == "Food & Dining"
        assert dec["expense_by_category"][1]["amount"] == "85.40"

        nov_res: Response = client.get("/api/v1/dashboard/summary?month=2026-11")
        assert nov_res.status_code == HTTPStatus.OK
        nov: dict[str, Any] = nov_res.json()
        assert nov["monthly_income"] == "0.00"
        assert nov["monthly_expense"] == "50.00"
        assert nov["net_cashflow"] == "-50.00"
        assert len(nov["recent_transactions"]) == 1

        # Delete the Utilities expense -> reversal cancels it in December
        assert (
            client.delete(
                f"/api/v1/transactions/{utilities_tx_id}",
                headers=headers,
            ).status_code
            == HTTPStatus.NO_CONTENT
        )
        # Edit the November expense to move it to December with a new amount
        assert (
            client.put(
                f"/api/v1/transactions/{nov_tx_id}",
                headers=headers,
                json={
                    "transaction_type": "expense",
                    "transaction_date": "2026-12-10",
                    "amount": "75.00",
                    "description": "Moved groceries",
                    "account_id": bank_id,
                    "category_id": groceries_id,
                },
            ).status_code
            == HTTPStatus.OK
        )

        nov_after: dict[str, Any] = client.get(
            "/api/v1/dashboard/summary?month=2026-11",
        ).json()
        assert nov_after["monthly_expense"] == "0.00"
        assert nov_after["expense_by_category"] == []
        assert nov_after["recent_transactions"] == []

        dec_after: dict[str, Any] = client.get(
            "/api/v1/dashboard/summary?month=2026-12",
        ).json()
        assert dec_after["monthly_income"] == "2500.00"
        assert dec_after["monthly_expense"] == "160.40"
        assert dec_after["net_cashflow"] == "2339.60"
        assert len(dec_after["expense_by_category"]) == 1
        assert dec_after["expense_by_category"][0]["category_name"] == "Groceries"
        assert dec_after["expense_by_category"][0]["amount"] == "160.40"


def test_dashboard_summary_zero_decimal_currency_and_user_isolation(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client_a, TestClient(app) as client_b:
        headers_a: dict[str, str] = _setup_user(
            client_a,
            settings=integration_settings,
            email="dash-jpy@example.com",
            currency="JPY",
        )
        _setup_user(
            client_b,
            settings=integration_settings,
            email="dash-other@example.com",
            currency="EUR",
        )

        wallet_a: str = client_a.post(
            "/api/v1/accounts",
            headers=headers_a,
            json={
                "name": "Yen Wallet",
                "account_type": "cash",
                "opening_balance": "10000",
                "opening_balance_date": "2026-12-01",
            },
        ).json()["id"]
        groceries_a: str = next(
            c["id"]
            for c in client_a.get("/api/v1/categories").json()
            if c["name"] == "Groceries"
        )
        assert (
            client_a.post(
                "/api/v1/transactions",
                headers=headers_a,
                json={
                    "transaction_type": "expense",
                    "transaction_date": "2026-12-06",
                    "amount": "1500",
                    "description": "Ramen",
                    "account_id": wallet_a,
                    "category_id": groceries_a,
                },
            ).status_code
            == HTTPStatus.CREATED
        )

        summary_a: dict[str, Any] = client_a.get(
            "/api/v1/dashboard/summary?month=2026-12",
        ).json()
        summary_b: dict[str, Any] = client_b.get(
            "/api/v1/dashboard/summary?month=2026-12",
        ).json()

        assert summary_a["currency"] == "JPY"
        assert summary_a["monthly_income"] == "0"
        assert summary_a["monthly_expense"] == "1500"
        assert summary_a["net_cashflow"] == "-1500"
        assert summary_a["total_balance"] == "8500"

        assert summary_b["currency"] == "EUR"
        assert summary_b["monthly_income"] == "0.00"
        assert summary_b["monthly_expense"] == "0.00"
        assert summary_b["total_balance"] == "0.00"
        assert summary_b["accounts"] == []


def test_dashboard_summary_aggregates_and_reverses_split_transactions(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client:
        headers: dict[str, str] = _setup_user(
            client,
            settings=integration_settings,
            email="dash-split@example.com",
            currency="EUR",
        )

        bank_id: str = client.post(
            "/api/v1/accounts",
            headers=headers,
            json={
                "name": "Checking",
                "account_type": "bank",
                "opening_balance": "500.00",
                "opening_balance_date": "2026-12-01",
            },
        ).json()["id"]

        categories: list[dict[str, Any]] = client.get("/api/v1/categories").json()
        groceries_id: str = next(
            c["id"] for c in categories if c["name"] == "Groceries"
        )
        home_goods_id: str = next(
            c["id"] for c in categories if c["name"] == "Home Goods"
        )

        split_id: str = client.post(
            "/api/v1/transactions",
            headers=headers,
            json={
                "transaction_type": "expense",
                "transaction_date": "2026-12-08",
                "amount": "150.00",
                "description": "Department store",
                "account_id": bank_id,
                "splits": [
                    {"category_id": groceries_id, "amount": "60.00"},
                    {"category_id": home_goods_id, "amount": "90.00"},
                ],
            },
        ).json()["id"]

        summary: dict[str, Any] = client.get(
            "/api/v1/dashboard/summary?month=2026-12",
        ).json()
        assert summary["monthly_expense"] == "150.00"
        assert summary["total_balance"] == "350.00"
        assert [
            (item["category_name"], item["amount"])
            for item in summary["expense_by_category"]
        ] == [("Home Goods", "90.00"), ("Groceries", "60.00")]
        assert summary["recent_transactions"][0]["is_split"] is True
        assert len(summary["recent_transactions"][0]["splits"]) == 2

        assert (
            client.delete(
                f"/api/v1/transactions/{split_id}",
                headers=headers,
            ).status_code
            == HTTPStatus.NO_CONTENT
        )

        after_delete: dict[str, Any] = client.get(
            "/api/v1/dashboard/summary?month=2026-12",
        ).json()
        assert after_delete["monthly_expense"] == "0.00"
        assert after_delete["total_balance"] == "500.00"
        assert after_delete["expense_by_category"] == []
