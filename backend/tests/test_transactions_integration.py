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
from sqlalchemy.sql import Select

from app.core.config import Settings
from app.main import create_app
from app.models.account import Account, AccountType
from app.models.ledger import JournalEntry, JournalEntryType, JournalLine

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


def test_income_expense_transfer_balances_and_zero_sum_invariants(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client:
        headers: dict[str, str] = _setup_user(
            client,
            settings=integration_settings,
            email="ledger@example.com",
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
        salary_cat_id: str = next(
            c["id"]
            for c in categories
            if c["name"] == "Salary" and c["parent_id"] is None
        )
        food_parent_id: str = next(
            c["id"]
            for c in categories
            if c["name"] == "Food & Dining" and c["parent_id"] is None
        )
        groceries_cat_id: str = next(
            c["id"] for c in categories if c["name"] == "Groceries"
        )

        float_res: Response = client.post(
            "/api/v1/transactions",
            headers=headers,
            json={
                "transaction_type": "expense",
                "transaction_date": "2026-12-02",
                "amount": 50.25,
                "description": "Float rejected",
                "account_id": bank_id,
                "category_id": groceries_cat_id,
            },
        )
        assert float_res.status_code == HTTPStatus.UNPROCESSABLE_ENTITY

        income_res: Response = client.post(
            "/api/v1/transactions",
            headers=headers,
            json={
                "transaction_type": "income",
                "transaction_date": "2026-12-02",
                "amount": "2500.00",
                "description": "Monthly salary",
                "account_id": bank_id,
                "category_id": salary_cat_id,
            },
        )
        assert income_res.status_code == HTTPStatus.CREATED
        assert income_res.json()["amount"] == "2500.00"

        expense_res: Response = client.post(
            "/api/v1/transactions",
            headers=headers,
            json={
                "transaction_type": "expense",
                "transaction_date": "2026-12-03",
                "amount": "85.40",
                "description": "Weekly groceries",
                "account_id": card_id,
                "category_id": groceries_cat_id,
            },
        )
        assert expense_res.status_code == HTTPStatus.CREATED
        assert expense_res.json()["category_name"] == "Groceries"

        transfer_res: Response = client.post(
            "/api/v1/transactions",
            headers=headers,
            json={
                "transaction_type": "transfer",
                "transaction_date": "2026-12-04",
                "amount": "285.40",
                "description": "Credit card payment",
                "account_id": bank_id,
                "destination_account_id": card_id,
            },
        )
        assert transfer_res.status_code == HTTPStatus.CREATED
        assert transfer_res.json()["destination_account_id"] == card_id

        assert client.get(f"/api/v1/accounts/{bank_id}").json()["balance"] == "3214.60"
        assert client.get(f"/api/v1/accounts/{card_id}").json()["balance"] == "0.00"

        food_txs: list[dict[str, Any]] = client.get(
            f"/api/v1/transactions?category_id={food_parent_id}",
        ).json()
        assert len(food_txs) == 1
        assert food_txs[0]["description"] == "Weekly groceries"

        assert (
            client.delete(
                f"/api/v1/categories/{groceries_cat_id}",
                headers=headers,
            ).status_code
            == HTTPStatus.CONFLICT
        )

    with Session(clean_integration_db) as db:
        per_entry_sums = db.execute(
            select(
                JournalLine.entry_id,
                JournalLine.currency,
                func.sum(JournalLine.amount),
            ).group_by(JournalLine.entry_id, JournalLine.currency),
        ).all()
        assert len(per_entry_sums) == 5  # 2 opening balances + 3 manual entries
        assert all(Decimal(row[2]) == Decimal("0") for row in per_entry_sums)

        income_sys_total: Decimal | None = db.scalar(
            select(func.sum(JournalLine.amount))
            .join(Account, Account.id == JournalLine.account_id)
            .where(Account.account_type == AccountType.INCOME),
        )
        expense_sys_total: Decimal | None = db.scalar(
            select(func.sum(JournalLine.amount))
            .join(Account, Account.id == JournalLine.account_id)
            .where(Account.account_type == AccountType.EXPENSE),
        )
        assert income_sys_total == Decimal("-2500.0000")
        assert expense_sys_total == Decimal("85.4000")


def test_transaction_edit_and_delete_use_immutable_reversals(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client:
        headers: dict[str, str] = _setup_user(
            client,
            settings=integration_settings,
            email="reversals@example.com",
            currency="JPY",
        )
        wallet_id: str = client.post(
            "/api/v1/accounts",
            headers=headers,
            json={
                "name": "Yen Wallet",
                "account_type": "cash",
                "opening_balance": "10000",
                "opening_balance_date": "2026-12-01",
            },
        ).json()["id"]

        categories: list[dict[str, Any]] = client.get("/api/v1/categories").json()
        food_id: str = next(c["id"] for c in categories if c["name"] == "Groceries")

        bad_jpy: Response = client.post(
            "/api/v1/transactions",
            headers=headers,
            json={
                "transaction_type": "expense",
                "transaction_date": "2026-12-02",
                "amount": "1500.5",
                "description": "Ramen",
                "account_id": wallet_id,
                "category_id": food_id,
            },
        )
        assert bad_jpy.status_code == HTTPStatus.UNPROCESSABLE_ENTITY

        created_res: Response = client.post(
            "/api/v1/transactions",
            headers=headers,
            json={
                "transaction_type": "expense",
                "transaction_date": "2026-12-02",
                "amount": "1500",
                "description": "Ramen",
                "account_id": wallet_id,
                "category_id": food_id,
            },
        )
        assert created_res.status_code == HTTPStatus.CREATED
        original_id: str = created_res.json()["id"]
        assert client.get(f"/api/v1/accounts/{wallet_id}").json()["balance"] == "8500"

        edited_res: Response = client.put(
            f"/api/v1/transactions/{original_id}",
            headers=headers,
            json={
                "transaction_type": "expense",
                "transaction_date": "2026-12-02",
                "amount": "2000",
                "description": "Ramen + Gyoza",
                "account_id": wallet_id,
                "category_id": food_id,
            },
        )
        assert edited_res.status_code == HTTPStatus.OK
        edited_body: dict[str, Any] = edited_res.json()
        replacement_id: str = edited_body["id"]
        assert replacement_id != original_id
        assert edited_body["supersedes_entry_id"] == original_id
        assert edited_body["amount"] == "2000"
        assert client.get(f"/api/v1/accounts/{wallet_id}").json()["balance"] == "8000"

        assert (
            client.get(f"/api/v1/transactions/{original_id}").status_code
            == HTTPStatus.NOT_FOUND
        )

        del_res: Response = client.delete(
            f"/api/v1/transactions/{replacement_id}",
            headers=headers,
        )
        assert del_res.status_code == HTTPStatus.NO_CONTENT
        assert client.get(f"/api/v1/accounts/{wallet_id}").json()["balance"] == "10000"
        assert client.get("/api/v1/transactions").json() == []

    with Session(clean_integration_db) as db:
        entries_stmt: Select[JournalEntry] = select(JournalEntry)
        entries: list[JournalEntry] = list(db.scalars(entries_stmt).all())
        reversals: list[JournalEntry] = [
            e for e in entries if e.entry_type == JournalEntryType.REVERSAL
        ]
        # 1 opening + 1 original + 1 reversal + 1 replacement + 1 reversal = 5
        assert len(entries) == 5
        assert len(reversals) == 2
        assert all(str(r.transaction_date) == "2026-12-02" for r in reversals)


def test_transaction_per_user_isolation_and_csrf(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client_a, TestClient(app) as client_b:
        headers_a: dict[str, str] = _setup_user(
            client_a,
            settings=integration_settings,
            email="txa@example.com",
        )
        headers_b: dict[str, str] = _setup_user(
            client_b,
            settings=integration_settings,
            email="txb@example.com",
        )

        acc_a: str = client_a.post(
            "/api/v1/accounts",
            headers=headers_a,
            json={"name": "A Bank", "account_type": "bank"},
        ).json()["id"]
        acc_b: str = client_b.post(
            "/api/v1/accounts",
            headers=headers_b,
            json={"name": "B Bank", "account_type": "bank"},
        ).json()["id"]

        cat_a: str = next(
            c["id"]
            for c in client_a.get("/api/v1/categories").json()
            if c["name"] == "Groceries"
        )
        cat_b: str = next(
            c["id"]
            for c in client_b.get("/api/v1/categories").json()
            if c["name"] == "Groceries"
        )

        assert (
            client_a.post(
                "/api/v1/transactions",
                json={
                    "transaction_type": "expense",
                    "transaction_date": "2026-12-05",
                    "amount": "10.00",
                    "description": "No CSRF",
                    "account_id": acc_a,
                    "category_id": cat_a,
                },
            ).status_code
            == HTTPStatus.FORBIDDEN
        )

        tx_a_id: str = client_a.post(
            "/api/v1/transactions",
            headers=headers_a,
            json={
                "transaction_type": "expense",
                "transaction_date": "2026-12-05",
                "amount": "25.00",
                "description": "Private A",
                "account_id": acc_a,
                "category_id": cat_a,
            },
        ).json()["id"]

        assert (
            client_b.get(f"/api/v1/transactions/{tx_a_id}").status_code
            == HTTPStatus.NOT_FOUND
        )
        assert (
            client_b.delete(
                f"/api/v1/transactions/{tx_a_id}",
                headers=headers_b,
            ).status_code
            == HTTPStatus.NOT_FOUND
        )

        assert (
            client_b.post(
                "/api/v1/transactions",
                headers=headers_b,
                json={
                    "transaction_type": "expense",
                    "transaction_date": "2026-12-05",
                    "amount": "10.00",
                    "description": "Cross account",
                    "account_id": acc_a,
                    "category_id": cat_b,
                },
            ).status_code
            == HTTPStatus.NOT_FOUND
        )
        assert (
            client_b.post(
                "/api/v1/transactions",
                headers=headers_b,
                json={
                    "transaction_type": "expense",
                    "transaction_date": "2026-12-05",
                    "amount": "10.00",
                    "description": "Cross category",
                    "account_id": acc_b,
                    "category_id": cat_a,
                },
            ).status_code
            == HTTPStatus.NOT_FOUND
        )


def test_split_transactions_lifecycle_validation_and_reversals(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client:
        headers: dict[str, str] = _setup_user(
            client,
            settings=integration_settings,
            email="splits@example.com",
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
        cash_id: str = client.post(
            "/api/v1/accounts",
            headers=headers,
            json={"name": "Cash", "account_type": "cash", "opening_balance": "0.00"},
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
        salary_id: str = next(
            c["id"]
            for c in categories
            if c["name"] == "Salary" and c["parent_id"] is None
        )
        bonus_id: str = next(c["id"] for c in categories if c["name"] == "Bonus")

        invalid_payloads: list[dict[str, Any]] = [
            {
                "transaction_type": "expense",
                "transaction_date": "2026-12-05",
                "amount": "100.00",
                "description": "Invalid both",
                "account_id": bank_id,
                "category_id": groceries_id,
                "splits": [
                    {"category_id": groceries_id, "amount": "60.00"},
                    {"category_id": home_goods_id, "amount": "40.00"},
                ],
            },
            {
                "transaction_type": "expense",
                "transaction_date": "2026-12-05",
                "amount": "100.00",
                "description": "Single split",
                "account_id": bank_id,
                "splits": [{"category_id": groceries_id, "amount": "100.00"}],
            },
            {
                "transaction_type": "expense",
                "transaction_date": "2026-12-05",
                "amount": "100.00",
                "description": "Bad sum",
                "account_id": bank_id,
                "splits": [
                    {"category_id": groceries_id, "amount": "60.00"},
                    {"category_id": home_goods_id, "amount": "39.99"},
                ],
            },
            {
                "transaction_type": "expense",
                "transaction_date": "2026-12-05",
                "amount": "100.00",
                "description": "Wrong kind",
                "account_id": bank_id,
                "splits": [
                    {"category_id": groceries_id, "amount": "60.00"},
                    {"category_id": salary_id, "amount": "40.00"},
                ],
            },
            {
                "transaction_type": "expense",
                "transaction_date": "2026-12-05",
                "amount": "100.00",
                "description": "Too many decimals",
                "account_id": bank_id,
                "splits": [
                    {"category_id": groceries_id, "amount": "60.005"},
                    {"category_id": home_goods_id, "amount": "39.995"},
                ],
            },
            {
                "transaction_type": "transfer",
                "transaction_date": "2026-12-05",
                "amount": "100.00",
                "description": "Split transfer",
                "account_id": bank_id,
                "destination_account_id": cash_id,
                "splits": [
                    {"category_id": groceries_id, "amount": "60.00"},
                    {"category_id": home_goods_id, "amount": "40.00"},
                ],
            },
        ]
        for bad_payload in invalid_payloads:
            bad_res: Response = client.post(
                "/api/v1/transactions",
                headers=headers,
                json=bad_payload,
            )
            assert bad_res.status_code == HTTPStatus.UNPROCESSABLE_ENTITY

        split_res: Response = client.post(
            "/api/v1/transactions",
            headers=headers,
            json={
                "transaction_type": "expense",
                "transaction_date": "2026-12-06",
                "amount": "120.50",
                "description": "Hypermarket run",
                "account_id": bank_id,
                "splits": [
                    {
                        "category_id": groceries_id,
                        "amount": "55.50",
                        "memo": "Fresh food",
                    },
                    {
                        "category_id": home_goods_id,
                        "amount": "40.00",
                        "memo": "Kitchen supplies",
                    },
                    {
                        "category_id": groceries_id,
                        "amount": "25.00",
                        "memo": "Pantry staples",
                    },
                ],
            },
        )
        assert split_res.status_code == HTTPStatus.CREATED
        split_body: dict[str, Any] = split_res.json()
        split_tx_id: str = split_body["id"]
        assert split_body["is_split"] is True
        assert split_body["category_id"] is None
        assert split_body["category_name"] is None
        assert split_body["amount"] == "120.50"
        assert [s["amount"] for s in split_body["splits"]] == [
            "55.50",
            "40.00",
            "25.00",
        ]
        assert [s["memo"] for s in split_body["splits"]] == [
            "Fresh food",
            "Kitchen supplies",
            "Pantry staples",
        ]
        assert client.get(f"/api/v1/accounts/{bank_id}").json()["balance"] == "879.50"

        inc_split_res: Response = client.post(
            "/api/v1/transactions",
            headers=headers,
            json={
                "transaction_type": "income",
                "transaction_date": "2026-12-07",
                "amount": "3000.00",
                "description": "December payroll",
                "account_id": bank_id,
                "splits": [
                    {"category_id": salary_id, "amount": "2500.00"},
                    {
                        "category_id": bonus_id,
                        "amount": "500.00",
                        "memo": "Year-end bonus",
                    },
                ],
            },
        )
        assert inc_split_res.status_code == HTTPStatus.CREATED
        assert inc_split_res.json()["is_split"] is True
        assert client.get(f"/api/v1/accounts/{bank_id}").json()["balance"] == "3879.50"

        food_filtered: list[dict[str, Any]] = client.get(
            f"/api/v1/transactions?category_id={food_parent_id}",
        ).json()
        assert len(food_filtered) == 1
        assert food_filtered[0]["id"] == split_tx_id

        assert (
            client.delete(
                f"/api/v1/categories/{home_goods_id}",
                headers=headers,
            ).status_code
            == HTTPStatus.CONFLICT
        )

        edited_res: Response = client.put(
            f"/api/v1/transactions/{split_tx_id}",
            headers=headers,
            json={
                "transaction_type": "expense",
                "transaction_date": "2026-12-06",
                "amount": "90.00",
                "description": "Hypermarket corrected",
                "account_id": bank_id,
                "category_id": groceries_id,
            },
        )
        assert edited_res.status_code == HTTPStatus.OK
        edited_body: dict[str, Any] = edited_res.json()
        assert edited_body["is_split"] is False
        assert edited_body["category_id"] == groceries_id
        assert len(edited_body["splits"]) == 1
        assert client.get(f"/api/v1/accounts/{bank_id}").json()["balance"] == "3910.00"

        assert (
            client.delete(
                f"/api/v1/transactions/{edited_body['id']}",
                headers=headers,
            ).status_code
            == HTTPStatus.NO_CONTENT
        )
        assert client.get(f"/api/v1/accounts/{bank_id}").json()["balance"] == "4000.00"

    with Session(clean_integration_db) as db:
        per_entry_sums = db.execute(
            select(
                JournalLine.entry_id,
                JournalLine.currency,
                func.sum(JournalLine.amount),
            ).group_by(JournalLine.entry_id, JournalLine.currency),
        ).all()
        assert all(Decimal(row[2]) == Decimal("0") for row in per_entry_sums)

        reversals: list[JournalEntry] = list(
            db.scalars(
                select(JournalEntry).where(
                    JournalEntry.entry_type == JournalEntryType.REVERSAL,
                ),
            ).all(),
        )
        assert len(reversals) == 2
        split_reversal: JournalEntry = next(
            r for r in reversals if r.description == "Reversal: Hypermarket run"
        )
        rev_lines: list[JournalLine] = list(
            db.scalars(
                select(JournalLine)
                .where(JournalLine.entry_id == split_reversal.id)
                .order_by(JournalLine.line_order.asc()),
            ).all(),
        )
        assert len(rev_lines) == 4
        assert [line.line_order for line in rev_lines] == [0, 1, 2, 3]
        assert rev_lines[0].category_id is None
        assert all(line.category_id is not None for line in rev_lines[1:])
        assert [line.memo for line in rev_lines[1:]] == [
            "Fresh food",
            "Kitchen supplies",
            "Pantry staples",
        ]
