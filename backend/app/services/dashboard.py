import re
import uuid
from datetime import date, timedelta
from decimal import Decimal
from http import HTTPStatus
from typing import Final

from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app.core.errors import AppError, ValidationErrorItem
from app.core.money import format_money
from app.models.account import Account, AccountType
from app.models.category import Category
from app.models.ledger import JournalEntry, JournalLine
from app.models.user import User
from app.schemas.account import AccountResponse
from app.schemas.dashboard import CategorySpendingItem, DashboardSummaryResponse
from app.schemas.transaction import TransactionResponse
from app.services.account import list_accounts
from app.services.transaction import list_transactions

MONTH_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[1-9]\d{3}-(0[1-9]|1[0-2])$")


def parse_month_range(month: str | None) -> tuple[str, date, date, date]:
    """Return (YYYY-MM, period_start, period_end, next_month_start)."""
    year: int
    month_num: int
    if month is None:
        today: date = date.today()
        year = today.year
        month_num = today.month
    else:
        stripped: str = month.strip()
        if not MONTH_PATTERN.match(stripped):
            raise AppError(
                status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                code="validation_error",
                message="Request validation failed.",
                details=[
                    ValidationErrorItem(
                        field="query.month",
                        message="Month must be in YYYY-MM format.",
                        type="value_error",
                    ),
                ],
            )
        year_part: str
        month_part: str
        year_part, month_part = stripped.split("-", maxsplit=1)
        year = int(year_part)
        month_num = int(month_part)

    normalized_month: str = f"{year:04d}-{month_num:02d}"
    period_start: date = date(year, month_num, 1)
    next_month_start: date = (
        date(year + 1, 1, 1) if month_num == 12 else date(year, month_num + 1, 1)
    )
    period_end: date = next_month_start - timedelta(days=1)
    return normalized_month, period_start, period_end, next_month_start


def get_dashboard_summary(
    db: Session,
    *,
    user: User,
    month: str | None = None,
    recent_limit: int = 5,
) -> DashboardSummaryResponse:
    if user.base_currency is None:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="onboarding_required",
            message="Complete onboarding and select a base currency first.",
        )

    currency: str = user.base_currency
    normalized_month: str
    period_start: date
    period_end: date
    next_month_start: date
    normalized_month, period_start, period_end, next_month_start = parse_month_range(
        month,
    )

    totals_stmt = (
        select(
            Account.account_type,
            func.coalesce(func.sum(JournalLine.amount), Decimal("0")),
        )
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .join(Account, Account.id == JournalLine.account_id)
        .where(
            JournalEntry.user_id == user.id,
            JournalEntry.transaction_date >= period_start,
            JournalEntry.transaction_date < next_month_start,
            Account.user_id == user.id,
            Account.is_system.is_(True),
            Account.currency == currency,
            Account.account_type.in_((AccountType.INCOME, AccountType.EXPENSE)),
        )
        .group_by(Account.account_type)
    )

    monthly_income: Decimal = Decimal("0")
    monthly_expense: Decimal = Decimal("0")
    for row in db.execute(totals_stmt).all():
        account_type: AccountType = AccountType(row[0])
        raw_total: Decimal = Decimal(row[1])
        if account_type is AccountType.INCOME:
            monthly_income = -raw_total
        elif account_type is AccountType.EXPENSE:
            monthly_expense = raw_total

    net_cashflow: Decimal = monthly_income - monthly_expense

    parent_category = aliased(Category)
    category_total_expr = func.coalesce(func.sum(JournalLine.amount), Decimal("0"))
    breakdown_stmt = (
        select(
            Category.id,
            Category.name,
            parent_category.name,
            category_total_expr,
        )
        .join(JournalEntry, JournalEntry.category_id == Category.id)
        .join(JournalLine, JournalLine.entry_id == JournalEntry.id)
        .join(Account, Account.id == JournalLine.account_id)
        .outerjoin(parent_category, parent_category.id == Category.parent_id)
        .where(
            JournalEntry.user_id == user.id,
            JournalEntry.transaction_date >= period_start,
            JournalEntry.transaction_date < next_month_start,
            Category.user_id == user.id,
            Account.user_id == user.id,
            Account.is_system.is_(True),
            Account.account_type == AccountType.EXPENSE,
            Account.currency == currency,
        )
        .group_by(Category.id, Category.name, parent_category.name)
        .having(category_total_expr > Decimal("0"))
        .order_by(category_total_expr.desc(), Category.name.asc())
    )

    expense_by_category: list[CategorySpendingItem] = []
    for breakdown_row in db.execute(breakdown_stmt).all():
        cat_id: uuid.UUID = breakdown_row[0]
        cat_name: str = breakdown_row[1]
        parent_name: str | None = breakdown_row[2]
        cat_amount: Decimal = Decimal(breakdown_row[3])
        expense_by_category.append(
            CategorySpendingItem(
                category_id=cat_id,
                category_name=cat_name,
                parent_category_name=parent_name,
                amount=format_money(cat_amount, currency),
            ),
        )

    account_items: list[tuple[Account, Decimal]] = list_accounts(
        db,
        user=user,
        include_archived=False,
    )
    total_balance: Decimal = sum(
        (balance for _, balance in account_items),
        Decimal("0"),
    )
    account_responses: list[AccountResponse] = [
        AccountResponse.from_account(account, balance=balance)
        for account, balance in account_items
    ]

    recent_transactions: list[TransactionResponse] = list_transactions(
        db,
        user=user,
        date_from=period_start,
        date_to=period_end,
        limit=recent_limit,
        offset=0,
    )

    return DashboardSummaryResponse(
        month=normalized_month,
        period_start=period_start,
        period_end=period_end,
        currency=currency,
        monthly_income=format_money(monthly_income, currency),
        monthly_expense=format_money(monthly_expense, currency),
        net_cashflow=format_money(net_cashflow, currency),
        total_balance=format_money(total_balance, currency),
        accounts=account_responses,
        expense_by_category=expense_by_category,
        recent_transactions=recent_transactions,
    )
