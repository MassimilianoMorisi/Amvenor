import uuid
from datetime import date

from pydantic import BaseModel

from app.schemas.account import AccountResponse
from app.schemas.budget import BudgetItemResponse
from app.schemas.transaction import TransactionResponse


class CategorySpendingItem(BaseModel):
    category_id: uuid.UUID
    category_name: str
    parent_category_name: str | None
    amount: str


class DashboardBudgetSummary(BaseModel):
    total_budgeted: str
    total_spent: str
    total_remaining: str
    percent_used: str
    over_budget_count: int
    items: list[BudgetItemResponse]


class DashboardSummaryResponse(BaseModel):
    month: str
    period_start: date
    period_end: date
    currency: str
    monthly_income: str
    monthly_expense: str
    net_cashflow: str
    total_balance: str
    accounts: list[AccountResponse]
    expense_by_category: list[CategorySpendingItem]
    recent_transactions: list[TransactionResponse]
    budget_summary: DashboardBudgetSummary
    due_recurring_count: int
