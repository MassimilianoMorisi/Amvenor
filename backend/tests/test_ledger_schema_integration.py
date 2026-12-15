import uuid
from datetime import date
from decimal import Decimal
from http import HTTPStatus
from typing import Final

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

from app.core.config import Settings
from app.core.security import hash_password
from app.main import create_app
from app.models.account import Account, AccountType
from app.models.category import Category, CategoryKind
from app.models.ledger import JournalEntry, JournalEntryType, JournalLine
from app.models.user import User
from app.services.default_categories import DEFAULT_CATEGORIES, seed_default_categories
from app.services.user import has_financial_records

pytestmark: Final[pytest.MarkDecorator] = pytest.mark.integration

STRONG_PASSWORD: Final[str] = "AmvenorStrongPass123!"


def _create_user(db: Session, *, email: str) -> User:
    user: User = User(
        email=email,
        password_hash=hash_password(STRONG_PASSWORD),
        base_currency="EUR",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _extract_csrf_cookie(response: Response, cookie_name: str) -> str:
    prefix: str = f"{cookie_name}="
    for header in response.headers.get_list("set-cookie"):
        if header.startswith(prefix):
            return header.split(";", maxsplit=1)[0].split("=", maxsplit=1)[1]
    raise AssertionError(f"Missing Set-Cookie header for {cookie_name!r}")


def test_register_seeds_default_categories_without_locking_base_currency(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client:
        reg_res: Response = client.post(
            "/api/v1/auth/register",
            json={"email": "seeded@example.com", "password": STRONG_PASSWORD},
        )
        assert reg_res.status_code == HTTPStatus.CREATED
        csrf_token: str = _extract_csrf_cookie(
            reg_res,
            integration_settings.csrf_cookie_name,
        )
        csrf_headers: dict[str, str] = {"X-CSRF-Token": csrf_token}

        set_eur: Response = client.patch(
            "/api/v1/users/me",
            headers=csrf_headers,
            json={"base_currency": "EUR"},
        )
        assert set_eur.status_code == HTTPStatus.OK

        set_usd: Response = client.patch(
            "/api/v1/users/me",
            headers=csrf_headers,
            json={"base_currency": "USD"},
        )
        assert set_usd.status_code == HTTPStatus.OK
        assert set_usd.json()["base_currency"] == "USD"

    expected_parents: int = len(DEFAULT_CATEGORIES)
    expected_children: int = sum(len(spec.subcategories) for spec in DEFAULT_CATEGORIES)

    with Session(clean_integration_db) as db:
        user_stmt: Select[User] = select(User).where(User.email == "seeded@example.com")
        user: User | None = db.scalar(user_stmt)
        assert user is not None

        cat_stmt: Select[Category] = select(Category).where(Category.user_id == user.id)
        categories: list[Category] = list(db.scalars(cat_stmt).all())
        parents: list[Category] = [c for c in categories if c.parent_id is None]
        children: list[Category] = [c for c in categories if c.parent_id is not None]

        assert len(parents) == expected_parents
        assert len(children) == expected_children
        assert all(c.is_default for c in categories)
        assert has_financial_records(db, user.id) is False

        assert seed_default_categories(db, user_id=user.id) == []


def test_has_financial_records_locks_base_currency_once_money_account_exists(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client:
        reg_res: Response = client.post(
            "/api/v1/auth/register",
            json={"email": "lock@example.com", "password": STRONG_PASSWORD},
        )
        csrf_token: str = _extract_csrf_cookie(
            reg_res,
            integration_settings.csrf_cookie_name,
        )
        csrf_headers: dict[str, str] = {"X-CSRF-Token": csrf_token}

        onboard_res: Response = client.patch(
            "/api/v1/users/me",
            headers=csrf_headers,
            json={"base_currency": "EUR"},
        )
        assert onboard_res.status_code == HTTPStatus.OK

        with Session(clean_integration_db) as db:
            user_stmt: Select[User] = select(User).where(
                User.email == "lock@example.com",
            )
            user: User | None = db.scalar(user_stmt)
            assert user is not None

            system_account: Account = Account(
                user_id=user.id,
                name="System Equity",
                account_type=AccountType.EQUITY,
                currency="EUR",
                is_system=True,
            )
            db.add(system_account)
            db.commit()
            assert has_financial_records(db, user.id) is False

            wallet: Account = Account(
                user_id=user.id,
                name="Wallet",
                account_type=AccountType.CASH,
                currency="EUR",
                is_system=False,
            )
            db.add(wallet)
            db.commit()
            assert has_financial_records(db, user.id) is True

        locked_res: Response = client.patch(
            "/api/v1/users/me",
            headers=csrf_headers,
            json={"base_currency": "GBP"},
        )
        assert locked_res.status_code == HTTPStatus.CONFLICT
        assert locked_res.json()["error"]["code"] == "base_currency_locked"


def test_account_and_ledger_database_constraints(
    clean_integration_db: Engine,
) -> None:
    with Session(clean_integration_db) as db:
        user: User = _create_user(db, email="constraints@example.com")

        db.add(
            Account(
                user_id=user.id,
                name="Invalid User Account",
                account_type=AccountType.EQUITY,
                currency="EUR",
                is_system=False,
            ),
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        db.add(
            Account(
                user_id=user.id,
                name="System Expense",
                account_type=AccountType.EXPENSE,
                currency="EUR",
                is_system=True,
            ),
        )
        db.commit()

        db.add(
            Account(
                user_id=user.id,
                name="Duplicate System Expense",
                account_type=AccountType.EXPENSE,
                currency="EUR",
                is_system=True,
            ),
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        self_cat_id: uuid.UUID = uuid.uuid4()
        db.add(
            Category(
                id=self_cat_id,
                user_id=user.id,
                parent_id=self_cat_id,
                name="Self Loop",
                kind=CategoryKind.EXPENSE,
            ),
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        bank: Account = Account(
            user_id=user.id,
            name="Main Bank",
            account_type=AccountType.BANK,
            currency="EUR",
            is_system=False,
        )
        db.add(bank)
        db.flush()

        opening: JournalEntry = JournalEntry(
            user_id=user.id,
            entry_type=JournalEntryType.OPENING_BALANCE,
            transaction_date=date(2026, 12, 8),
            description="Opening balance",
        )
        db.add(opening)
        db.flush()

        db.add(
            JournalLine(
                entry_id=opening.id,
                account_id=bank.id,
                currency="EUR",
                amount=Decimal("0.0000"),
            ),
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        # Re-add valid entry to test blank memo and negative line_order constraints
        bank = Account(
            user_id=user.id,
            name="Main Bank",
            account_type=AccountType.BANK,
            currency="EUR",
            is_system=False,
        )
        db.add(bank)
        db.flush()
        opening = JournalEntry(
            user_id=user.id,
            entry_type=JournalEntryType.OPENING_BALANCE,
            transaction_date=date(2026, 12, 8),
            description="Opening balance",
        )
        db.add(opening)
        db.commit()

        db.add(
            JournalLine(
                entry_id=opening.id,
                account_id=bank.id,
                currency="EUR",
                amount=Decimal("10.0000"),
                memo="   ",
            ),
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        db.add(
            JournalLine(
                entry_id=opening.id,
                account_id=bank.id,
                currency="EUR",
                amount=Decimal("10.0000"),
                line_order=-1,
            ),
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_protective_fks_block_direct_delete_while_gdpr_user_delete_cascades(
    clean_integration_db: Engine,
) -> None:
    with Session(clean_integration_db) as db:
        user: User = _create_user(db, email="gdpr@example.com")

        parent_cat: Category = Category(
            user_id=user.id,
            name="Food",
            kind=CategoryKind.EXPENSE,
        )
        db.add(parent_cat)
        db.flush()

        child_cat: Category = Category(
            user_id=user.id,
            parent_id=parent_cat.id,
            name="Groceries",
            kind=CategoryKind.EXPENSE,
        )
        bank: Account = Account(
            user_id=user.id,
            name="Checking",
            account_type=AccountType.BANK,
            currency="EUR",
            is_system=False,
        )
        sys_expense: Account = Account(
            user_id=user.id,
            name="System Expense",
            account_type=AccountType.EXPENSE,
            currency="EUR",
            is_system=True,
        )
        db.add_all([child_cat, bank, sys_expense])
        db.flush()

        expense_entry: JournalEntry = JournalEntry(
            user_id=user.id,
            entry_type=JournalEntryType.EXPENSE,
            transaction_date=date(2026, 12, 8),
            description="Supermarket",
        )
        db.add(expense_entry)
        db.flush()

        db.add_all(
            [
                JournalLine(
                    entry_id=expense_entry.id,
                    account_id=bank.id,
                    currency="EUR",
                    amount=Decimal("-42.5000"),
                    line_order=0,
                ),
                JournalLine(
                    entry_id=expense_entry.id,
                    account_id=sys_expense.id,
                    category_id=child_cat.id,
                    currency="EUR",
                    amount=Decimal("42.5000"),
                    line_order=1,
                ),
            ],
        )
        db.flush()

        reversal_entry: JournalEntry = JournalEntry(
            user_id=user.id,
            entry_type=JournalEntryType.REVERSAL,
            transaction_date=expense_entry.transaction_date,
            description="Reversal: Supermarket",
            reverses_entry_id=expense_entry.id,
        )
        db.add(reversal_entry)
        db.flush()

        db.add_all(
            [
                JournalLine(
                    entry_id=reversal_entry.id,
                    account_id=bank.id,
                    currency="EUR",
                    amount=Decimal("42.5000"),
                    line_order=0,
                ),
                JournalLine(
                    entry_id=reversal_entry.id,
                    account_id=sys_expense.id,
                    category_id=child_cat.id,
                    currency="EUR",
                    amount=Decimal("-42.5000"),
                    line_order=1,
                ),
            ],
        )
        db.commit()

        db.add(
            JournalEntry(
                user_id=user.id,
                entry_type=JournalEntryType.REVERSAL,
                transaction_date=expense_entry.transaction_date,
                description="Duplicate reversal",
                reverses_entry_id=expense_entry.id,
            ),
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        stored_bank: Account | None = db.get(Account, bank.id)
        assert stored_bank is not None
        db.delete(stored_bank)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        stored_cat: Category | None = db.get(Category, child_cat.id)
        assert stored_cat is not None
        db.delete(stored_cat)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        stored_user: User | None = db.get(User, user.id)
        assert stored_user is not None
        db.delete(stored_user)
        db.commit()

        assert db.scalar(select(func.count(User.id))) == 0
        assert db.scalar(select(func.count(Account.id))) == 0
        assert db.scalar(select(func.count(Category.id))) == 0
        assert db.scalar(select(func.count(JournalEntry.id))) == 0
        assert db.scalar(select(func.count(JournalLine.id))) == 0
