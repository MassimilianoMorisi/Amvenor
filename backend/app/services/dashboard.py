import uuid
from datetime import date
from decimal import Decimal
from http import HTTPStatus

from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app.core.dates import parse_month_range
from app.core.errors import AppError
from app.core.money import format_money
from app.models.account import Account, AccountType
from app.models.category import Category
from app.models.ledger import JournalEntry, JournalLine
from app.models.user import User
from app.schemas.account import AccountResponse
from app.schemas.budget import MonthlyBudgetsResponse
from app.schemas.dashboard import (
    CategorySpendingItem,
    DashboardBudgetSummary,
    DashboardGoalsSummary,
    DashboardSummaryResponse,
)
from app.schemas.goal import SavingsGoalListResponse
from app.schemas.transaction import TransactionResponse
from app.services.account import list_accounts
from app.services.budget import list_monthly_budgets
from app.services.goal import list_goals
from app.services.recurring import count_due_recurring_rules
from app.services.transaction import list_transactions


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
        .join(JournalLine, JournalLine.category_id == Category.id)
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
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

    monthly_budgets: MonthlyBudgetsResponse = list_monthly_budgets(
        db,
        user=user,
        month=normalized_month,
    )
    budget_summary: DashboardBudgetSummary = DashboardBudgetSummary(
        total_budgeted=monthly_budgets.total_budgeted,
        total_spent=monthly_budgets.total_spent,
        total_remaining=monthly_budgets.total_remaining,
        percent_used=monthly_budgets.percent_used,
        over_budget_count=monthly_budgets.over_budget_count,
        items=monthly_budgets.budgets,
    )

    active_goals: SavingsGoalListResponse = list_goals(
        db,
        user=user,
        include_archived=False,
    )
    goals_summary: DashboardGoalsSummary = DashboardGoalsSummary(
        total_target=active_goals.total_target,
        total_saved=active_goals.total_saved,
        total_remaining=active_goals.total_remaining,
        percent_complete=active_goals.percent_complete,
        active_count=active_goals.active_count,
        completed_count=active_goals.completed_count,
        items=active_goals.goals,
    )

    due_recurring_count: int = count_due_recurring_rules(db, user_id=user.id)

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
        budget_summary=budget_summary,
        goals_summary=goals_summary,
        due_recurring_count=due_recurring_count,
    )
