import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from http import HTTPStatus
from typing import Final

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

from app.core.errors import AppError
from app.models.account import SYSTEM_ACCOUNT_TYPES, Account, AccountType
from app.models.category import Category
from app.models.ledger import JournalEntry, JournalEntryType, JournalLine

SYSTEM_ACCOUNT_NAMES: Final[dict[AccountType, str]] = {
    AccountType.EQUITY: "System Equity",
    AccountType.INCOME: "System Income",
    AccountType.EXPENSE: "System Expense",
}

CATEGORIZABLE_SYSTEM_TYPES: Final[frozenset[AccountType]] = frozenset(
    {AccountType.INCOME, AccountType.EXPENSE},
)


@dataclass(frozen=True)
class PostingSpec:
    account_id: uuid.UUID
    currency: str
    amount: Decimal
    category_id: uuid.UUID | None = None
    memo: str | None = None
    line_order: int = 0


def get_or_create_system_account(
    db: Session,
    *,
    user_id: uuid.UUID,
    account_type: AccountType,
    currency: str,
) -> Account:
    if account_type not in SYSTEM_ACCOUNT_TYPES:
        raise ValueError(f"{account_type!r} is not a system account type.")

    stmt: Select[Account] = select(Account).where(
        Account.user_id == user_id,
        Account.account_type == account_type,
        Account.currency == currency,
        Account.is_system.is_(True),
    )
    existing: Account | None = db.scalar(stmt)
    if existing is not None:
        return existing

    system_account: Account = Account(
        user_id=user_id,
        name=f"{SYSTEM_ACCOUNT_NAMES[account_type]} ({currency})",
        account_type=account_type,
        currency=currency,
        is_system=True,
        is_archived=False,
    )
    try:
        with db.begin_nested():
            db.add(system_account)
            db.flush()
        return system_account
    except IntegrityError:
        existing_after_race: Account | None = db.scalar(stmt)
        if existing_after_race is None:
            raise
        return existing_after_race


def post_journal_entry(
    db: Session,
    *,
    user_id: uuid.UUID,
    entry_type: JournalEntryType,
    transaction_date: date,
    description: str,
    notes: str | None,
    postings: Sequence[PostingSpec],
    reverses_entry_id: uuid.UUID | None = None,
    supersedes_entry_id: uuid.UUID | None = None,
) -> JournalEntry:
    """Validate double-entry invariants and stage an immutable journal entry."""
    if len(postings) < 2:
        raise ValueError("A journal entry requires at least two postings.")

    account_ids: set[uuid.UUID] = {posting.account_id for posting in postings}
    accounts_stmt: Select[Account] = select(Account).where(
        Account.id.in_(account_ids),
        Account.user_id == user_id,
    )
    accounts_by_id: dict[uuid.UUID, Account] = {
        account.id: account for account in db.scalars(accounts_stmt).all()
    }
    if len(accounts_by_id) != len(account_ids):
        raise AppError(
            status_code=HTTPStatus.NOT_FOUND,
            code="account_not_found",
            message="One or more accounts were not found.",
        )

    category_ids: set[uuid.UUID] = {
        posting.category_id for posting in postings if posting.category_id is not None
    }
    if category_ids:
        categories_stmt: Select[uuid.UUID] = select(Category.id).where(
            Category.id.in_(category_ids),
            Category.user_id == user_id,
        )
        found_category_ids: set[uuid.UUID] = set(db.scalars(categories_stmt).all())
        if len(found_category_ids) != len(category_ids):
            raise AppError(
                status_code=HTTPStatus.NOT_FOUND,
                code="category_not_found",
                message="One or more categories were not found.",
            )

    currency_totals: defaultdict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    for posting in postings:
        if posting.amount == Decimal("0"):
            raise ValueError("Journal line amount must be non-zero.")
        if posting.line_order < 0:
            raise ValueError("Journal line order must be non-negative.")
        if posting.memo is not None and not posting.memo.strip():
            raise ValueError("Journal line memo must not be blank.")

        account: Account = accounts_by_id[posting.account_id]
        if posting.currency != account.currency:
            raise ValueError("Journal line currency must match account currency.")

        account_type: AccountType = AccountType(account.account_type)
        if posting.category_id is not None and (
            not account.is_system or account_type not in CATEGORIZABLE_SYSTEM_TYPES
        ):
            raise ValueError(
                "Only system income and expense journal lines may carry a category.",
            )
        currency_totals[posting.currency] += posting.amount

    for currency, total in currency_totals.items():
        if total != Decimal("0"):
            raise ValueError(
                f"Unbalanced journal entry for currency {currency}: sum={total}.",
            )

    entry: JournalEntry = JournalEntry(
        user_id=user_id,
        entry_type=entry_type,
        transaction_date=transaction_date,
        description=description,
        notes=notes,
        reverses_entry_id=reverses_entry_id,
        supersedes_entry_id=supersedes_entry_id,
    )
    db.add(entry)
    db.flush()

    lines: list[JournalLine] = [
        JournalLine(
            entry_id=entry.id,
            account_id=posting.account_id,
            category_id=posting.category_id,
            currency=posting.currency,
            amount=posting.amount,
            memo=posting.memo,
            line_order=posting.line_order,
        )
        for posting in postings
    ]
    db.add_all(lines)
    db.flush()
    return entry


def reverse_journal_entry(
    db: Session,
    *,
    user_id: uuid.UUID,
    entry: JournalEntry,
) -> JournalEntry:
    """Stage a reversal entry with negated amounts and the original transaction date."""
    if entry.user_id != user_id:
        raise AppError(
            status_code=HTTPStatus.NOT_FOUND,
            code="transaction_not_found",
            message="Transaction not found.",
        )
    if entry.entry_type == JournalEntryType.REVERSAL:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="cannot_reverse_reversal",
            message="A reversal entry cannot be reversed.",
        )

    existing_reversal_stmt: Select[uuid.UUID] = (
        select(JournalEntry.id)
        .where(JournalEntry.reverses_entry_id == entry.id)
        .limit(1)
    )
    if db.scalar(existing_reversal_stmt) is not None:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="transaction_already_reversed",
            message="This transaction has already been reversed.",
        )

    lines_stmt: Select[JournalLine] = (
        select(JournalLine)
        .where(JournalLine.entry_id == entry.id)
        .order_by(JournalLine.line_order.asc(), JournalLine.id.asc())
    )
    original_lines: list[JournalLine] = list(db.scalars(lines_stmt).all())
    if len(original_lines) < 2:
        raise ValueError("Cannot reverse a journal entry with fewer than two lines.")

    reversed_postings: list[PostingSpec] = [
        PostingSpec(
            account_id=line.account_id,
            currency=line.currency,
            amount=-line.amount,
            category_id=line.category_id,
            memo=line.memo,
            line_order=line.line_order,
        )
        for line in original_lines
    ]
    reversal_description: str = f"Reversal: {entry.description}"[:200]

    return post_journal_entry(
        db,
        user_id=user_id,
        entry_type=JournalEntryType.REVERSAL,
        transaction_date=entry.transaction_date,
        description=reversal_description,
        notes=entry.notes,
        postings=reversed_postings,
        reverses_entry_id=entry.id,
    )


def get_account_balances(
    db: Session,
    *,
    user_id: uuid.UUID,
    account_ids: Sequence[uuid.UUID] | None = None,
) -> dict[uuid.UUID, Decimal]:
    """Compute derived balances as SUM(journal_lines.amount) per account."""
    stmt = (
        select(
            JournalLine.account_id,
            func.coalesce(func.sum(JournalLine.amount), Decimal("0")),
        )
        .join(Account, Account.id == JournalLine.account_id)
        .where(Account.user_id == user_id)
        .group_by(JournalLine.account_id)
    )
    if account_ids is not None:
        if not account_ids:
            return {}
        stmt = stmt.where(JournalLine.account_id.in_(account_ids))

    balances: dict[uuid.UUID, Decimal] = {}
    for row in db.execute(stmt).all():
        account_id: uuid.UUID = row[0]
        total: Decimal = Decimal(row[1])
        balances[account_id] = total
    return balances
