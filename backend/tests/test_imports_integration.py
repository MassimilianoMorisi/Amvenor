import json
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


def test_csv_import_guards_csrf_size_limit_and_isolation(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client_a, TestClient(app) as client_b:
        csv_bytes: bytes = b"Date,Description,Amount\n2026-12-01,Coffee,-3.50\n"

        assert (
            client_a.post(
                "/api/v1/imports/csv/preview",
                files={"file": ("stmt.csv", csv_bytes, "text/csv")},
            ).status_code
            == HTTPStatus.UNAUTHORIZED
        )

        headers_a: dict[str, str] = _setup_user(
            client_a,
            settings=integration_settings,
            email="import-a@example.com",
            currency=None,
        )
        headers_b: dict[str, str] = _setup_user(
            client_b,
            settings=integration_settings,
            email="import-b@example.com",
            currency="EUR",
        )

        assert (
            client_a.post(
                "/api/v1/imports/csv/preview",
                files={"file": ("stmt.csv", csv_bytes, "text/csv")},
            ).status_code
            == HTTPStatus.FORBIDDEN
        )

        pre_onboard: Response = client_a.post(
            "/api/v1/imports/csv/preview",
            headers=headers_a,
            files={"file": ("stmt.csv", csv_bytes, "text/csv")},
        )
        assert pre_onboard.status_code == HTTPStatus.CONFLICT
        assert pre_onboard.json()["error"]["code"] == "onboarding_required"

        assert (
            client_a.patch(
                "/api/v1/users/me",
                headers=headers_a,
                json={"base_currency": "EUR"},
            ).status_code
            == HTTPStatus.OK
        )

        oversized: bytes = b"a" * (2 * 1024 * 1024 + 10)
        too_large: Response = client_a.post(
            "/api/v1/imports/csv/preview",
            headers=headers_a,
            files={"file": ("big.csv", oversized, "text/csv")},
        )
        assert too_large.status_code == HTTPStatus.CONTENT_TOO_LARGE
        assert too_large.json()["error"]["code"] == "file_too_large"

        bank_b_id: str = client_b.post(
            "/api/v1/accounts",
            headers=headers_b,
            json={"name": "B Bank", "account_type": "bank"},
        ).json()["id"]

        cross_preview: Response = client_a.post(
            "/api/v1/imports/csv/preview",
            headers=headers_a,
            files={"file": ("stmt.csv", csv_bytes, "text/csv")},
            data={"options": json.dumps({"account_id": bank_b_id})},
        )
        assert cross_preview.status_code == HTTPStatus.NOT_FOUND


def test_csv_import_signed_dedup_commit_and_atomic_rollback(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client:
        headers: dict[str, str] = _setup_user(
            client,
            settings=integration_settings,
            email="import-flow@example.com",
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

        categories: list[dict[str, Any]] = client.get("/api/v1/categories").json()
        groceries_id: str = next(
            c["id"] for c in categories if c["name"] == "Groceries"
        )
        other_expense_id: str = next(
            c["id"] for c in categories if c["name"] == "Other Expense"
        )
        salary_id: str = next(
            c["id"]
            for c in categories
            if c["name"] == "Salary" and c["parent_id"] is None
        )

        assert (
            client.post(
                "/api/v1/transactions",
                headers=headers,
                json={
                    "transaction_type": "expense",
                    "transaction_date": "2026-12-02",
                    "amount": "42.50",
                    "description": "Local Market",
                    "account_id": bank_id,
                    "category_id": groceries_id,
                },
            ).status_code
            == HTTPStatus.CREATED
        )

        csv_content: str = (
            "Date,Description,Amount,Category,Notes\n"
            "2026-12-02,Local Market,-42.50,Groceries,Duplicate row\n"
            "2026-12-03,Monthly Payroll,2500.00,Salary,December pay\n"
            "2026-12-04,Corner Cafe,-6.25,UnknownCat,Morning coffee\n"
            "2026-12-04,Corner Cafe,-6.25,,Second coffee\n"
            "2026-12-05,Bad Amount,not-a-number,Groceries,\n"
        )

        preview_res: Response = client.post(
            "/api/v1/imports/csv/preview",
            headers=headers,
            files={
                "file": (
                    "statement.csv",
                    csv_content.encode("utf-8"),
                    "text/csv",
                ),
            },
            data={
                "options": json.dumps(
                    {
                        "account_id": bank_id,
                        "default_expense_category_id": other_expense_id,
                        "default_income_category_id": salary_id,
                    },
                ),
            },
        )
        assert preview_res.status_code == HTTPStatus.OK
        preview: dict[str, Any] = preview_res.json()
        assert preview["detected_delimiter"] == ","
        assert preview["detected_date_format"] == "YYYY-MM-DD"
        assert preview["decimal_separator"] == "."
        assert preview["summary"] == {
            "total_rows": 5,
            "ready_count": 3,
            "duplicate_count": 1,
            "skipped_count": 0,
            "error_count": 1,
            "in_file_duplicate_count": 1,
        }

        rows: list[dict[str, Any]] = preview["rows"]
        assert rows[0]["status"] == "duplicate"
        assert rows[0]["selected"] is False
        assert rows[1]["status"] == "ready"
        assert rows[1]["transaction_type"] == "income"
        assert rows[1]["category_id"] == salary_id
        assert rows[2]["status"] == "ready"
        assert rows[2]["category_id"] == other_expense_id
        assert rows[3]["status"] == "ready"
        assert rows[3]["is_in_file_duplicate"] is True
        assert rows[4]["status"] == "error"

        bad_commit: Response = client.post(
            "/api/v1/imports/csv/commit",
            headers=headers,
            json={
                "account_id": bank_id,
                "skip_duplicates": True,
                "rows": [
                    {
                        "row_number": 3,
                        "transaction_type": "income",
                        "transaction_date": "2026-12-03",
                        "amount": "2500.00",
                        "description": "Monthly Payroll",
                        "category_id": salary_id,
                    },
                    {
                        "row_number": 4,
                        "transaction_type": "expense",
                        "transaction_date": "2026-12-04",
                        "amount": "6.25",
                        "description": "Wrong Category Kind",
                        "category_id": salary_id,
                    },
                ],
            },
        )
        assert bad_commit.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
        assert "Row 4:" in bad_commit.json()["error"]["message"]
        assert len(client.get("/api/v1/transactions").json()) == 1

        commit_res: Response = client.post(
            "/api/v1/imports/csv/commit",
            headers=headers,
            json={
                "account_id": bank_id,
                "skip_duplicates": True,
                "rows": [
                    {
                        "row_number": 2,
                        "transaction_type": "expense",
                        "transaction_date": "2026-12-02",
                        "amount": "42.50",
                        "description": "Local Market",
                        "category_id": groceries_id,
                    },
                    {
                        "row_number": 3,
                        "transaction_type": "income",
                        "transaction_date": "2026-12-03",
                        "amount": "2500.00",
                        "description": "Monthly Payroll",
                        "notes": "December pay",
                        "category_id": salary_id,
                    },
                    {
                        "row_number": 4,
                        "transaction_type": "expense",
                        "transaction_date": "2026-12-04",
                        "amount": "6.25",
                        "description": "Corner Cafe",
                        "category_id": other_expense_id,
                    },
                ],
            },
        )
        assert commit_res.status_code == HTTPStatus.CREATED
        commit_body: dict[str, Any] = commit_res.json()
        assert commit_body["imported_count"] == 2
        assert commit_body["skipped_duplicate_count"] == 1
        assert len(commit_body["transactions"]) == 2

        acct_after: dict[str, Any] = client.get(f"/api/v1/accounts/{bank_id}").json()
        assert acct_after["balance"] == "3451.25"

    with Session(clean_integration_db) as db:
        assert db.scalar(select(func.sum(JournalLine.amount))) == Decimal("0")


def test_csv_import_round_trip_with_amvenor_export_and_comma_debit_credit(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client:
        headers: dict[str, str] = _setup_user(
            client,
            settings=integration_settings,
            email="import-roundtrip@example.com",
            currency="EUR",
        )

        bank_a_id: str = client.post(
            "/api/v1/accounts",
            headers=headers,
            json={"name": "Source Bank", "account_type": "bank"},
        ).json()["id"]
        bank_b_id: str = client.post(
            "/api/v1/accounts",
            headers=headers,
            json={"name": "Target Bank", "account_type": "bank"},
        ).json()["id"]

        categories: list[dict[str, Any]] = client.get("/api/v1/categories").json()
        groceries_id: str = next(
            c["id"] for c in categories if c["name"] == "Groceries"
        )
        salary_id: str = next(
            c["id"]
            for c in categories
            if c["name"] == "Salary" and c["parent_id"] is None
        )

        for payload in (
            {
                "transaction_type": "income",
                "transaction_date": "2026-12-01",
                "amount": "1500.00",
                "description": "Freelance Invoice",
                "account_id": bank_a_id,
                "category_id": salary_id,
            },
            {
                "transaction_type": "expense",
                "transaction_date": "2026-12-02",
                "amount": "85.40",
                "description": "Supermarket",
                "account_id": bank_a_id,
                "category_id": groceries_id,
            },
            {
                "transaction_type": "transfer",
                "transaction_date": "2026-12-03",
                "amount": "200.00",
                "description": "Savings move",
                "account_id": bank_a_id,
                "destination_account_id": bank_b_id,
            },
        ):
            assert (
                client.post(
                    "/api/v1/transactions",
                    headers=headers,
                    json=payload,
                ).status_code
                == HTTPStatus.CREATED
            )

        exported_csv: bytes = client.get(
            "/api/v1/export/transactions.csv",
        ).content

        rt_preview_res: Response = client.post(
            "/api/v1/imports/csv/preview",
            headers=headers,
            files={
                "file": ("amvenor-transactions.csv", exported_csv, "text/csv"),
            },
            data={"options": json.dumps({"account_id": bank_b_id})},
        )
        assert rt_preview_res.status_code == HTTPStatus.OK
        rt_preview: dict[str, Any] = rt_preview_res.json()
        assert rt_preview["applied_mapping"]["amount_mode"] == "type_column"
        assert rt_preview["summary"]["ready_count"] == 2
        assert rt_preview["summary"]["skipped_count"] == 1
        assert rt_preview["summary"]["error_count"] == 0

        eu_csv: str = (
            "Date;Description;Debit;Credit\n"
            "10/12/2026;Electricity Bill;125,40;\n"
            "11/12/2026;Tax Refund;;1.050,00\n"
        )
        eu_preview_res: Response = client.post(
            "/api/v1/imports/csv/preview",
            headers=headers,
            files={
                "file": ("bank-eu.csv", eu_csv.encode("utf-8"), "text/csv"),
            },
            data={
                "options": json.dumps(
                    {
                        "account_id": bank_b_id,
                        "decimal_separator": ",",
                        "default_expense_category_id": groceries_id,
                        "default_income_category_id": salary_id,
                    },
                ),
            },
        )
        assert eu_preview_res.status_code == HTTPStatus.OK
        eu_preview: dict[str, Any] = eu_preview_res.json()
        assert eu_preview["detected_delimiter"] == ";"
        assert eu_preview["detected_date_format"] == "DD/MM/YYYY"
        assert eu_preview["applied_mapping"]["amount_mode"] == "debit_credit"
        assert eu_preview["summary"]["ready_count"] == 2
        assert eu_preview["rows"][0]["transaction_type"] == "expense"
        assert eu_preview["rows"][0]["amount"] == "125.40"
        assert eu_preview["rows"][1]["transaction_type"] == "income"
        assert eu_preview["rows"][1]["amount"] == "1050.00"
