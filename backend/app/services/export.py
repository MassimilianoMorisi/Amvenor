import csv
import io
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Final

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.sql import Select

from app.core.money import format_money
from app.models.account import Account, AccountType
from app.models.attachment import TransactionAttachment
from app.models.budget import Budget
from app.models.category import Category
from app.models.goal import SavingsGoal, SavingsGoalContribution
from app.models.ledger import JournalEntry, JournalEntryType, JournalLine
from app.models.recurring import RecurrenceFrequency, RecurringRule
from app.models.user import User
from app.schemas.account import AccountResponse
from app.schemas.category import CategoryResponse
from app.schemas.export import (
    ExportBudget,
    ExportGoalContribution,
    ExportJournalEntry,
    ExportJournalLine,
    ExportRecurringRule,
    ExportSavingsGoal,
    ExportTransactionAttachment,
    FullDataExportResponse,
)
from app.schemas.transaction import TransactionResponse, TransactionType
from app.schemas.user import UserResponse
from app.services.account import list_accounts
from app.services.category import list_categories
from app.services.transaction import list_transactions

CSV_FORMULA_PREFIXES: Final[tuple[str, ...]] = ("=", "+", "-", "@", "\t", "\r")
CSV_FORMULA_LEADING_CHARS: Final[tuple[str, ...]] = ("=", "+", "-", "@")
CSV_HEADERS: Final[tuple[str, ...]] = (
    "id",
    "transaction_date",
    "transaction_type",
    "amount",
    "currency",
    "description",
    "account_name",
    "destination_account_name",
    "category_name",
    "is_split",
    "split_memo",
    "notes",
    "created_at",
)


def sanitize_csv_cell(value: str | None) -> str:
    """Neutralize spreadsheet formula injection on user-supplied text cells."""
    if value is None or not value:
        return ""
    if value.startswith(CSV_FORMULA_PREFIXES) or value.lstrip(" ").startswith(
        CSV_FORMULA_LEADING_CHARS,
    ):
        return f"'{value}"
    return value


def export_transactions_csv(
    db: Session,
    *,
    user: User,
    date_from: date | None = None,
    date_to: date | None = None,
    account_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    transaction_type: TransactionType | None = None,
) -> str:
    transactions: list[TransactionResponse] = list_transactions(
        db,
        user=user,
        date_from=date_from,
        date_to=date_to,
        account_id=account_id,
        category_id=category_id,
        transaction_type=transaction_type,
        limit=None,
        offset=0,
    )

    matching_category_ids: set[uuid.UUID] | None = None
    if category_id is not None:
        cat_stmt: Select[uuid.UUID] = select(Category.id).where(
            Category.user_id == user.id,
            or_(Category.id == category_id, Category.parent_id == category_id),
        )
        matching_category_ids = set(db.scalars(cat_stmt).all())

    buffer: io.StringIO = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(CSV_HEADERS)

    for tx in transactions:
        if tx.is_split:
            for split in tx.splits:
                if (
                    matching_category_ids is not None
                    and split.category_id not in matching_category_ids
                ):
                    continue
                writer.writerow(
                    [
                        str(tx.id),
                        tx.transaction_date.isoformat(),
                        tx.transaction_type.value,
                        split.amount,
                        tx.currency,
                        sanitize_csv_cell(tx.description),
                        sanitize_csv_cell(tx.account_name),
                        sanitize_csv_cell(tx.destination_account_name),
                        sanitize_csv_cell(split.category_name),
                        "true",
                        sanitize_csv_cell(split.memo),
                        sanitize_csv_cell(tx.notes),
                        tx.created_at.isoformat(),
                    ],
                )
        else:
            writer.writerow(
                [
                    str(tx.id),
                    tx.transaction_date.isoformat(),
                    tx.transaction_type.value,
                    tx.amount,
                    tx.currency,
                    sanitize_csv_cell(tx.description),
                    sanitize_csv_cell(tx.account_name),
                    sanitize_csv_cell(tx.destination_account_name),
                    sanitize_csv_cell(tx.category_name),
                    "false",
                    "",
                    sanitize_csv_cell(tx.notes),
                    tx.created_at.isoformat(),
                ],
            )

    return buffer.getvalue()


def export_full_user_data(
    db: Session,
    *,
    user: User,
) -> FullDataExportResponse:
    account_items: list[tuple[Account, Decimal]] = list_accounts(
        db,
        user=user,
        include_archived=True,
    )
    accounts: list[AccountResponse] = [
        AccountResponse.from_account(account, balance=balance)
        for account, balance in account_items
    ]

    category_models: list[Category] = list_categories(
        db,
        user=user,
        include_archived=True,
    )
    categories: list[CategoryResponse] = [
        CategoryResponse.from_category(category) for category in category_models
    ]

    budgets_stmt: Select[Budget] = (
        select(Budget)
        .options(joinedload(Budget.category))
        .where(Budget.user_id == user.id)
        .order_by(
            Budget.month.asc(),
            Budget.created_at.asc(),
            Budget.id.asc(),
        )
    )
    budget_models: list[Budget] = list(db.scalars(budgets_stmt).all())
    budgets: list[ExportBudget] = [
        ExportBudget(
            id=budget.id,
            category_id=budget.category_id,
            category_name=budget.category.name,
            month=budget.month,
            currency=budget.currency,
            amount=format_money(budget.amount, budget.currency),
            created_at=budget.created_at,
            updated_at=budget.updated_at,
        )
        for budget in budget_models
    ]

    recurring_stmt: Select[RecurringRule] = (
        select(RecurringRule)
        .options(
            joinedload(RecurringRule.account),
            joinedload(RecurringRule.destination_account),
            joinedload(RecurringRule.category),
        )
        .where(RecurringRule.user_id == user.id)
        .order_by(
            RecurringRule.created_at.asc(),
            RecurringRule.id.asc(),
        )
    )
    recurring_models: list[RecurringRule] = list(db.scalars(recurring_stmt).all())
    recurring_rules: list[ExportRecurringRule] = [
        ExportRecurringRule(
            id=rule.id,
            transaction_type=TransactionType(rule.transaction_type),
            amount=format_money(rule.amount, rule.currency),
            currency=rule.currency,
            description=rule.description,
            notes=rule.notes,
            account_id=rule.account_id,
            account_name=rule.account.name,
            destination_account_id=rule.destination_account_id,
            destination_account_name=(
                rule.destination_account.name
                if rule.destination_account is not None
                else None
            ),
            category_id=rule.category_id,
            category_name=(rule.category.name if rule.category is not None else None),
            frequency=RecurrenceFrequency(rule.frequency),
            interval=rule.interval,
            start_date=rule.start_date,
            end_date=rule.end_date,
            next_run_date=rule.next_run_date,
            is_active=rule.is_active,
            created_at=rule.created_at,
            updated_at=rule.updated_at,
        )
        for rule in recurring_models
    ]

    goals_stmt: Select[SavingsGoal] = (
        select(SavingsGoal)
        .options(
            joinedload(SavingsGoal.linked_account),
            joinedload(SavingsGoal.contributions),
        )
        .where(SavingsGoal.user_id == user.id)
        .order_by(
            SavingsGoal.created_at.asc(),
            SavingsGoal.id.asc(),
        )
    )
    goal_models: list[SavingsGoal] = list(db.scalars(goals_stmt).unique().all())
    savings_goals: list[ExportSavingsGoal] = []
    for goal in goal_models:
        sorted_contribs: list[SavingsGoalContribution] = sorted(
            goal.contributions,
            key=lambda c: (c.contribution_date, c.created_at, str(c.id)),
        )
        current_total: Decimal = sum(
            (c.amount for c in sorted_contribs),
            Decimal("0"),
        )
        savings_goals.append(
            ExportSavingsGoal(
                id=goal.id,
                name=goal.name,
                target_amount=format_money(goal.target_amount, goal.currency),
                current_amount=format_money(current_total, goal.currency),
                currency=goal.currency,
                target_date=goal.target_date,
                linked_account_id=goal.linked_account_id,
                linked_account_name=(
                    goal.linked_account.name
                    if goal.linked_account is not None
                    else None
                ),
                notes=goal.notes,
                is_archived=goal.is_archived,
                created_at=goal.created_at,
                updated_at=goal.updated_at,
                contributions=[
                    ExportGoalContribution(
                        id=c.id,
                        contribution_date=c.contribution_date,
                        amount=format_money(c.amount, c.currency),
                        currency=c.currency,
                        note=c.note,
                        created_at=c.created_at,
                    )
                    for c in sorted_contribs
                ],
            ),
        )

    attachments_stmt: Select[TransactionAttachment] = (
        select(TransactionAttachment)
        .where(TransactionAttachment.user_id == user.id)
        .order_by(
            TransactionAttachment.created_at.asc(),
            TransactionAttachment.id.asc(),
        )
    )
    attachment_models: list[TransactionAttachment] = list(
        db.scalars(attachments_stmt).all(),
    )
    attachments: list[ExportTransactionAttachment] = [
        ExportTransactionAttachment(
            id=att.id,
            journal_entry_id=att.journal_entry_id,
            original_filename=att.original_filename,
            content_type=att.content_type,
            size_bytes=att.size_bytes,
            sha256_hex=att.sha256_hex,
            created_at=att.created_at,
        )
        for att in attachment_models
    ]

    transactions: list[TransactionResponse] = list_transactions(
        db,
        user=user,
        limit=None,
        offset=0,
    )

    entries_stmt: Select[JournalEntry] = (
        select(JournalEntry)
        .options(
            joinedload(JournalEntry.lines).joinedload(JournalLine.account),
            joinedload(JournalEntry.lines).joinedload(JournalLine.category),
        )
        .where(JournalEntry.user_id == user.id)
        .order_by(
            JournalEntry.transaction_date.asc(),
            JournalEntry.created_at.asc(),
            JournalEntry.id.asc(),
        )
    )
    entries: list[JournalEntry] = list(db.scalars(entries_stmt).unique().all())

    journal_entries: list[ExportJournalEntry] = []
    for entry in entries:
        sorted_lines: list[JournalLine] = sorted(
            entry.lines,
            key=lambda line: (line.line_order, str(line.id)),
        )
        export_lines: list[ExportJournalLine] = [
            ExportJournalLine(
                id=line.id,
                account_id=line.account_id,
                account_name=line.account.name,
                account_type=AccountType(line.account.account_type),
                is_system_account=line.account.is_system,
                category_id=line.category_id,
                category_name=(
                    line.category.name if line.category is not None else None
                ),
                currency=line.currency,
                amount=format_money(line.amount, line.currency),
                memo=line.memo,
                line_order=line.line_order,
            )
            for line in sorted_lines
        ]
        journal_entries.append(
            ExportJournalEntry(
                id=entry.id,
                entry_type=JournalEntryType(entry.entry_type),
                transaction_date=entry.transaction_date,
                description=entry.description,
                notes=entry.notes,
                reverses_entry_id=entry.reverses_entry_id,
                supersedes_entry_id=entry.supersedes_entry_id,
                created_at=entry.created_at,
                lines=export_lines,
            ),
        )

    return FullDataExportResponse(
        exported_at=datetime.now(UTC),
        user=UserResponse.from_user(user),
        accounts=accounts,
        categories=categories,
        budgets=budgets,
        recurring_rules=recurring_rules,
        savings_goals=savings_goals,
        attachments=attachments,
        transactions=transactions,
        journal_entries=journal_entries,
    )
