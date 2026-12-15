import csv
import io
import json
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
    currency: str = "EUR",
) -> dict[str, str]:
    reg_res: Response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": STRONG_PASSWORD},
    )
    assert reg_res.status_code == HTTPStatus.CREATED
    headers: dict[str, str] = {
        "X-CSRF-Token": _extract_csrf_cookie(reg_res, settings.csrf_cookie_name),
    }
    assert (
        client.patch(
            "/api/v1/users/me",
            headers=headers,
            json={"base_currency": currency},
        ).status_code
        == HTTPStatus.OK
    )
    return headers


def test_export_endpoints_require_authentication(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client:
        assert (
            client.get("/api/v1/export/transactions.csv").status_code
            == HTTPStatus.UNAUTHORIZED
        )
        assert (
            client.get("/api/v1/export/data.json").status_code
            == HTTPStatus.UNAUTHORIZED
        )


def test_csv_export_filters_reversals_and_sanitizes_formula_injection(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client:
        headers: dict[str, str] = _setup_user(
            client,
            settings=integration_settings,
            email="csv-export@example.com",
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
                "name": "=Card",
                "account_type": "credit_card",
                "opening_balance": "0.00",
            },
        ).json()["id"]

        categories: list[dict[str, Any]] = client.get("/api/v1/categories").json()
        salary_id: str = next(
            c["id"]
            for c in categories
            if c["name"] == "Salary" and c["parent_id"] is None
        )
        food_parent_id: str = next(
            c["id"]
            for c in categories
            if c["name"] == "Food & Dining" and c["parent_id"] is None
        )
        groceries_id: str = next(
            c["id"] for c in categories if c["name"] == "Groceries"
        )

        assert (
            client.post(
                "/api/v1/transactions",
                headers=headers,
                json={
                    "transaction_type": "expense",
                    "transaction_date": "2026-12-02",
                    "amount": "45.50",
                    "description": "=SUM(A1:A2)",
                    "notes": "+cmd|' /C calc'!A0",
                    "account_id": card_id,
                    "category_id": groceries_id,
                },
            ).status_code
            == HTTPStatus.CREATED
        )

        deleted_tx_id: str = client.post(
            "/api/v1/transactions",
            headers=headers,
            json={
                "transaction_type": "income",
                "transaction_date": "2026-12-03",
                "amount": "200.00",
                "description": "Deleted bonus",
                "account_id": bank_id,
                "category_id": salary_id,
            },
        ).json()["id"]
        assert (
            client.delete(
                f"/api/v1/transactions/{deleted_tx_id}",
                headers=headers,
            ).status_code
            == HTTPStatus.NO_CONTENT
        )

        assert (
            client.post(
                "/api/v1/transactions",
                headers=headers,
                json={
                    "transaction_type": "transfer",
                    "transaction_date": "2026-12-04",
                    "amount": "45.50",
                    "description": "@Transfer note",
                    "account_id": bank_id,
                    "destination_account_id": card_id,
                },
            ).status_code
            == HTTPStatus.CREATED
        )

        csv_res: Response = client.get("/api/v1/export/transactions.csv")
        assert csv_res.status_code == HTTPStatus.OK
        assert csv_res.headers["content-type"].startswith("text/csv")
        assert (
            csv_res.headers["content-disposition"]
            == 'attachment; filename="amvenor-transactions.csv"'
        )
        assert csv_res.headers["cache-control"] == "no-store"

        rows: list[dict[str, str]] = list(
            csv.DictReader(io.StringIO(csv_res.text)),
        )
        assert len(rows) == 2

        assert rows[0]["transaction_type"] == "transfer"
        assert rows[0]["amount"] == "45.50"
        assert rows[0]["description"] == "'@Transfer note"
        assert rows[0]["account_name"] == "Checking"
        assert rows[0]["destination_account_name"] == "'=Card"
        assert rows[0]["category_name"] == ""
        assert rows[0]["is_split"] == "false"
        assert rows[0]["split_memo"] == ""

        assert rows[1]["transaction_type"] == "expense"
        assert rows[1]["amount"] == "45.50"
        assert rows[1]["description"] == "'=SUM(A1:A2)"
        assert rows[1]["notes"] == "'+cmd|' /C calc'!A0"
        assert rows[1]["account_name"] == "'=Card"
        assert rows[1]["category_name"] == "Groceries"
        assert rows[1]["is_split"] == "false"
        assert rows[1]["split_memo"] == ""

        filtered_res: Response = client.get(
            f"/api/v1/export/transactions.csv?category_id={food_parent_id}",
        )
        assert filtered_res.status_code == HTTPStatus.OK
        filtered_rows: list[dict[str, str]] = list(
            csv.DictReader(io.StringIO(filtered_res.text)),
        )
        assert len(filtered_rows) == 1
        assert filtered_rows[0]["category_name"] == "Groceries"


def test_json_export_contains_complete_data_without_secrets_and_isolates_users(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client_a, TestClient(app) as client_b:
        headers_a: dict[str, str] = _setup_user(
            client_a,
            settings=integration_settings,
            email="export-a@example.com",
            currency="EUR",
        )
        _setup_user(
            client_b,
            settings=integration_settings,
            email="export-b@example.com",
            currency="USD",
        )

        bank_a: str = client_a.post(
            "/api/v1/accounts",
            headers=headers_a,
            json={
                "name": "Main Bank",
                "account_type": "bank",
                "opening_balance": "500.00",
                "opening_balance_date": "2026-12-01",
            },
        ).json()["id"]
        assert (
            client_a.patch(
                f"/api/v1/accounts/{bank_a}",
                headers=headers_a,
                json={"is_archived": True},
            ).status_code
            == HTTPStatus.OK
        )
        assert (
            client_a.patch(
                f"/api/v1/accounts/{bank_a}",
                headers=headers_a,
                json={"is_archived": False},
            ).status_code
            == HTTPStatus.OK
        )

        groceries_a: str = next(
            c["id"]
            for c in client_a.get("/api/v1/categories").json()
            if c["name"] == "Groceries"
        )
        tx_id: str = client_a.post(
            "/api/v1/transactions",
            headers=headers_a,
            json={
                "transaction_type": "expense",
                "transaction_date": "2026-12-05",
                "amount": "25.00",
                "description": "Original snack",
                "account_id": bank_a,
                "category_id": groceries_a,
            },
        ).json()["id"]
        assert (
            client_a.put(
                f"/api/v1/transactions/{tx_id}",
                headers=headers_a,
                json={
                    "transaction_type": "expense",
                    "transaction_date": "2026-12-05",
                    "amount": "30.00",
                    "description": "Updated lunch",
                    "account_id": bank_a,
                    "category_id": groceries_a,
                },
            ).status_code
            == HTTPStatus.OK
        )
        assert (
            client_a.patch(
                f"/api/v1/accounts/{bank_a}",
                headers=headers_a,
                json={"is_archived": True},
            ).status_code
            == HTTPStatus.OK
        )

        json_res_a: Response = client_a.get("/api/v1/export/data.json")
        assert json_res_a.status_code == HTTPStatus.OK
        assert json_res_a.headers["content-type"].startswith("application/json")
        assert (
            json_res_a.headers["content-disposition"]
            == 'attachment; filename="amvenor-export.json"'
        )
        assert json_res_a.headers["cache-control"] == "no-store"

        raw_text_a: str = json_res_a.text
        assert "password_hash" not in raw_text_a
        assert "token_hash" not in raw_text_a
        assert "csrf_token" not in raw_text_a
        assert STRONG_PASSWORD not in raw_text_a

        data_a: dict[str, Any] = json.loads(raw_text_a)
        assert data_a["schema_version"] == "1.4"
        assert data_a["user"]["email"] == "export-a@example.com"
        assert data_a["user"]["base_currency"] == "EUR"
        assert len(data_a["accounts"]) == 1
        assert data_a["accounts"][0]["is_archived"] is True
        assert data_a["accounts"][0]["balance"] == "470.00"
        assert len(data_a["categories"]) > 0
        assert data_a["budgets"] == []
        assert data_a["recurring_rules"] == []
        assert data_a["savings_goals"] == []
        assert len(data_a["transactions"]) == 1
        assert data_a["transactions"][0]["description"] == "Updated lunch"
        assert len(data_a["journal_entries"]) == 4
        entry_types: list[str] = [e["entry_type"] for e in data_a["journal_entries"]]
        assert entry_types.count("opening_balance") == 1
        assert entry_types.count("expense") == 2
        assert entry_types.count("reversal") == 1

        data_b: dict[str, Any] = json.loads(
            client_b.get("/api/v1/export/data.json").text,
        )
        assert data_b["user"]["email"] == "export-b@example.com"
        assert data_b["accounts"] == []
        assert data_b["budgets"] == []
        assert data_b["recurring_rules"] == []
        assert data_b["savings_goals"] == []
        assert data_b["transactions"] == []
        assert data_b["journal_entries"] == []

        csv_b_rows: list[dict[str, str]] = list(
            csv.DictReader(
                io.StringIO(client_b.get("/api/v1/export/transactions.csv").text),
            ),
        )
        assert csv_b_rows == []


def test_exports_handle_split_transactions_and_category_filtering(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client:
        headers: dict[str, str] = _setup_user(
            client,
            settings=integration_settings,
            email="export-split@example.com",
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
        food_parent_id: str = next(
            c["id"]
            for c in categories
            if c["name"] == "Food & Dining" and c["parent_id"] is None
        )
        groceries_id: str = next(
            c["id"] for c in categories if c["name"] == "Groceries"
        )
        home_goods_id: str = next(
            c["id"] for c in categories if c["name"] == "Home Goods"
        )

        tx_id: str = client.post(
            "/api/v1/transactions",
            headers=headers,
            json={
                "transaction_type": "expense",
                "transaction_date": "2026-12-09",
                "amount": "110.00",
                "description": "Big store",
                "account_id": bank_id,
                "splits": [
                    {
                        "category_id": groceries_id,
                        "amount": "70.00",
                        "memo": "=1+1 food",
                    },
                    {
                        "category_id": home_goods_id,
                        "amount": "40.00",
                        "memo": "Towels",
                    },
                ],
            },
        ).json()["id"]

        csv_rows: list[dict[str, str]] = list(
            csv.DictReader(
                io.StringIO(client.get("/api/v1/export/transactions.csv").text),
            ),
        )
        assert len(csv_rows) == 2
        assert all(row["id"] == tx_id for row in csv_rows)
        assert all(row["is_split"] == "true" for row in csv_rows)
        assert csv_rows[0]["category_name"] == "Groceries"
        assert csv_rows[0]["amount"] == "70.00"
        assert csv_rows[0]["split_memo"] == "'=1+1 food"
        assert csv_rows[1]["category_name"] == "Home Goods"
        assert csv_rows[1]["amount"] == "40.00"
        assert csv_rows[1]["split_memo"] == "Towels"

        filtered_csv: list[dict[str, str]] = list(
            csv.DictReader(
                io.StringIO(
                    client.get(
                        f"/api/v1/export/transactions.csv?category_id={food_parent_id}",
                    ).text,
                ),
            ),
        )
        assert len(filtered_csv) == 1
        assert filtered_csv[0]["category_name"] == "Groceries"
        assert filtered_csv[0]["amount"] == "70.00"

        export_json: dict[str, Any] = json.loads(
            client.get("/api/v1/export/data.json").text,
        )
        assert export_json["schema_version"] == "1.4"
        assert export_json["transactions"][0]["is_split"] is True
        assert len(export_json["transactions"][0]["splits"]) == 2
        expense_entry: dict[str, Any] = next(
            e for e in export_json["journal_entries"] if e["entry_type"] == "expense"
        )
        assert "category_id" not in expense_entry
        assert [line["line_order"] for line in expense_entry["lines"]] == [0, 1, 2]
        assert expense_entry["lines"][0]["category_id"] is None
        assert expense_entry["lines"][1]["category_name"] == "Groceries"
        assert expense_entry["lines"][1]["memo"] == "=1+1 food"
        assert expense_entry["lines"][2]["category_name"] == "Home Goods"
        assert expense_entry["lines"][2]["memo"] == "Towels"
