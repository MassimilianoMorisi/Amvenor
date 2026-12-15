import uuid
from http import HTTPStatus

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

from app.core.errors import AppError
from app.models.account import Account
from app.models.budget import Budget
from app.models.goal import SavingsGoal
from app.models.ledger import JournalEntry
from app.models.recurring import RecurringRule
from app.models.user import User
from app.schemas.user import UpdateProfileRequest


def has_financial_records(db: Session, user_id: uuid.UUID) -> bool:
    """Return True once the user owns any currency-denominated financial records."""
    account_stmt: Select[uuid.UUID] = (
        select(Account.id)
        .where(Account.user_id == user_id, Account.is_system.is_(False))
        .limit(1)
    )
    if db.scalar(account_stmt) is not None:
        return True

    entry_stmt: Select[uuid.UUID] = (
        select(JournalEntry.id).where(JournalEntry.user_id == user_id).limit(1)
    )
    if db.scalar(entry_stmt) is not None:
        return True

    budget_stmt: Select[uuid.UUID] = (
        select(Budget.id).where(Budget.user_id == user_id).limit(1)
    )
    if db.scalar(budget_stmt) is not None:
        return True

    recurring_stmt: Select[uuid.UUID] = (
        select(RecurringRule.id).where(RecurringRule.user_id == user_id).limit(1)
    )
    if db.scalar(recurring_stmt) is not None:
        return True

    goal_stmt: Select[uuid.UUID] = (
        select(SavingsGoal.id).where(SavingsGoal.user_id == user_id).limit(1)
    )
    return db.scalar(goal_stmt) is not None


def update_user_profile(
    db: Session,
    *,
    user: User,
    payload: UpdateProfileRequest,
) -> User:
    fields_set: set[str] = payload.model_fields_set
    if not fields_set:
        return user

    if "display_name" in fields_set:
        user.display_name = payload.display_name

    if "base_currency" in fields_set:
        next_currency: str | None = payload.base_currency
        if next_currency is not None and next_currency != user.base_currency:
            if has_financial_records(db, user.id):
                raise AppError(
                    status_code=HTTPStatus.CONFLICT,
                    code="base_currency_locked",
                    message=(
                        "Base currency cannot be changed after financial records exist."
                    ),
                )
            user.base_currency = next_currency

    db.commit()
    db.refresh(user)
    return user
