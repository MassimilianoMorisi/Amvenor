import uuid
from datetime import date
from decimal import Decimal
from http import HTTPStatus

from sqlalchemy import or_, select
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

from app.core.errors import AppError, ValidationErrorItem
from app.core.money import validate_money_precision
from app.models.account import Account, AccountType
from app.models.goal import SavingsGoal
from app.models.ledger import JournalEntryType, JournalLine
from app.models.recurring import RecurringRule
from app.models.user import User
from app.schemas.account import CreateAccountRequest, UpdateAccountRequest
from app.services.ledger import (
    PostingSpec,
    get_account_balances,
    get_or_create_system_account,
    post_journal_entry,
)


def _get_user_money_account(
    db: Session,
    *,
    user_id: uuid.UUID,
    account_id: uuid.UUID,
) -> Account:
    stmt: Select[Account] = select(Account).where(
        Account.id == account_id,
        Account.user_id == user_id,
        Account.is_system.is_(False),
    )
    account: Account | None = db.scalar(stmt)
    if account is None:
        raise AppError(
            status_code=HTTPStatus.NOT_FOUND,
            code="account_not_found",
            message="Account not found.",
        )
    return account


def list_accounts(
    db: Session,
    *,
    user: User,
    include_archived: bool = False,
) -> list[tuple[Account, Decimal]]:
    stmt: Select[Account] = select(Account).where(
        Account.user_id == user.id,
        Account.is_system.is_(False),
    )
    if not include_archived:
        stmt = stmt.where(Account.is_archived.is_(False))
    stmt = stmt.order_by(Account.is_archived.asc(), Account.created_at.asc())

    accounts: list[Account] = list(db.scalars(stmt).all())
    if not accounts:
        return []

    balances: dict[uuid.UUID, Decimal] = get_account_balances(
        db,
        user_id=user.id,
        account_ids=[account.id for account in accounts],
    )
    return [(account, balances.get(account.id, Decimal("0"))) for account in accounts]


def get_account(
    db: Session,
    *,
    user: User,
    account_id: uuid.UUID,
) -> tuple[Account, Decimal]:
    account: Account = _get_user_money_account(
        db,
        user_id=user.id,
        account_id=account_id,
    )
    balances: dict[uuid.UUID, Decimal] = get_account_balances(
        db,
        user_id=user.id,
        account_ids=[account.id],
    )
    return account, balances.get(account.id, Decimal("0"))


def create_account(
    db: Session,
    *,
    user: User,
    payload: CreateAccountRequest,
) -> tuple[Account, Decimal]:
    if user.base_currency is None:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="onboarding_required",
            message="Complete onboarding and select a base currency first.",
        )

    currency: str = payload.currency or user.base_currency
    if currency != user.base_currency:
        raise AppError(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            code="currency_mismatch",
            message=(
                f"Account currency must match base currency ({user.base_currency})."
            ),
        )

    try:
        opening_balance: Decimal = validate_money_precision(
            payload.opening_balance,
            currency,
        )
    except ValueError as exc:
        raise AppError(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            code="validation_error",
            message="Request validation failed.",
            details=[
                ValidationErrorItem(
                    field="body.opening_balance",
                    message=str(exc),
                    type="value_error",
                ),
            ],
        ) from exc

    account: Account = Account(
        user_id=user.id,
        name=payload.name,
        account_type=payload.account_type,
        currency=currency,
        is_system=False,
        is_archived=False,
    )
    db.add(account)
    db.flush()

    if opening_balance != Decimal("0"):
        equity_account: Account = get_or_create_system_account(
            db,
            user_id=user.id,
            account_type=AccountType.EQUITY,
            currency=currency,
        )
        opening_date: date = payload.opening_balance_date or date.today()
        post_journal_entry(
            db,
            user_id=user.id,
            entry_type=JournalEntryType.OPENING_BALANCE,
            transaction_date=opening_date,
            description=f"Opening balance — {account.name}"[:200],
            notes=None,
            postings=(
                PostingSpec(
                    account_id=account.id,
                    currency=currency,
                    amount=opening_balance,
                    line_order=0,
                ),
                PostingSpec(
                    account_id=equity_account.id,
                    currency=currency,
                    amount=-opening_balance,
                    line_order=1,
                ),
            ),
        )

    db.commit()
    db.refresh(account)
    return account, opening_balance


def update_account(
    db: Session,
    *,
    user: User,
    account_id: uuid.UUID,
    payload: UpdateAccountRequest,
) -> tuple[Account, Decimal]:
    account: Account = _get_user_money_account(
        db,
        user_id=user.id,
        account_id=account_id,
    )
    fields_set: set[str] = payload.model_fields_set
    if "name" in fields_set and payload.name is not None:
        account.name = payload.name
    if "is_archived" in fields_set and payload.is_archived is not None:
        account.is_archived = payload.is_archived

    if fields_set:
        db.commit()
        db.refresh(account)

    balances: dict[uuid.UUID, Decimal] = get_account_balances(
        db,
        user_id=user.id,
        account_ids=[account.id],
    )
    return account, balances.get(account.id, Decimal("0"))


def delete_account(
    db: Session,
    *,
    user: User,
    account_id: uuid.UUID,
) -> None:
    account: Account = _get_user_money_account(
        db,
        user_id=user.id,
        account_id=account_id,
    )
    has_lines_stmt: Select[uuid.UUID] = (
        select(JournalLine.id).where(JournalLine.account_id == account.id).limit(1)
    )
    if db.scalar(has_lines_stmt) is not None:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="account_in_use",
            message=(
                "Accounts with ledger entries cannot be deleted; archive them instead."
            ),
        )

    has_recurring_stmt: Select[uuid.UUID] = (
        select(RecurringRule.id)
        .where(
            or_(
                RecurringRule.account_id == account.id,
                RecurringRule.destination_account_id == account.id,
            ),
        )
        .limit(1)
    )
    if db.scalar(has_recurring_stmt) is not None:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="account_in_use",
            message=(
                "Accounts referenced by recurring rules cannot be deleted; "
                "archive them instead."
            ),
        )

    has_goals_stmt: Select[uuid.UUID] = (
        select(SavingsGoal.id)
        .where(SavingsGoal.linked_account_id == account.id)
        .limit(1)
    )
    if db.scalar(has_goals_stmt) is not None:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="account_in_use",
            message=(
                "Accounts linked to savings goals cannot be deleted; "
                "unlink or archive them instead."
            ),
        )

    db.delete(account)
    db.commit()
