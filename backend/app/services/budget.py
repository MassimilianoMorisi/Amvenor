import uuid
from collections import defaultdict
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal
from http import HTTPStatus
from typing import Final

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.sql import Select

from app.core.dates import get_previous_month, parse_month_range
from app.core.errors import AppError, ValidationErrorItem
from app.core.money import format_money, validate_money_precision
from app.models.account import Account, AccountType
from app.models.budget import Budget
from app.models.category import Category, CategoryKind
from app.models.ledger import JournalEntry, JournalLine
from app.models.user import User
from app.schemas.budget import (
    BudgetItemResponse,
    BudgetStatus,
    CopyPreviousBudgetsResponse,
    CreateBudgetRequest,
    MonthlyBudgetsResponse,
    UpdateBudgetRequest,
)

PERCENT_QUANTIZER: Final[Decimal] = Decimal("0.1")
WARNING_THRESHOLD_PERCENT: Final[Decimal] = Decimal("80")
HUNDRED: Final[Decimal] = Decimal("100")


def _compute_percent_used(spent: Decimal, limit: Decimal) -> str:
    if limit <= Decimal("0"):
        return "0.0"
    raw_percent: Decimal = (spent * HUNDRED) / limit
    quantized: Decimal = raw_percent.quantize(
        PERCENT_QUANTIZER,
        rounding=ROUND_HALF_EVEN,
    )
    if quantized == Decimal("0"):
        quantized = Decimal("0.0")
    return f"{quantized:f}"


def _compute_budget_status(spent: Decimal, limit: Decimal) -> BudgetStatus:
    if spent > limit:
        return BudgetStatus.OVER_BUDGET
    if spent * HUNDRED >= limit * WARNING_THRESHOLD_PERCENT:
        return BudgetStatus.WARNING
    return BudgetStatus.ON_TRACK


def _require_onboarded_currency(user: User) -> str:
    if user.base_currency is None:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="onboarding_required",
            message="Complete onboarding and select a base currency first.",
        )
    return user.base_currency


def _get_user_budget(
    db: Session,
    *,
    user_id: uuid.UUID,
    budget_id: uuid.UUID,
) -> Budget:
    stmt: Select[Budget] = (
        select(Budget)
        .options(joinedload(Budget.category))
        .where(
            Budget.id == budget_id,
            Budget.user_id == user_id,
        )
    )
    budget: Budget | None = db.scalar(stmt)
    if budget is None:
        raise AppError(
            status_code=HTTPStatus.NOT_FOUND,
            code="budget_not_found",
            message="Budget not found.",
        )
    return budget


def _load_expense_category_map(
    db: Session,
    *,
    user_id: uuid.UUID,
) -> tuple[dict[uuid.UUID, Category], dict[uuid.UUID, list[uuid.UUID]]]:
    stmt: Select[Category] = select(Category).where(
        Category.user_id == user_id,
        Category.kind == CategoryKind.EXPENSE,
    )
    categories: list[Category] = list(db.scalars(stmt).all())
    by_id: dict[uuid.UUID, Category] = {cat.id: cat for cat in categories}
    children_by_parent: defaultdict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    for cat in categories:
        if cat.parent_id is not None:
            children_by_parent[cat.parent_id].append(cat.id)
    return by_id, dict(children_by_parent)


def _load_direct_monthly_spending(
    db: Session,
    *,
    user_id: uuid.UUID,
    currency: str,
    period_start: date,
    next_month_start: date,
) -> dict[uuid.UUID, Decimal]:
    stmt = (
        select(
            JournalLine.category_id,
            func.coalesce(func.sum(JournalLine.amount), Decimal("0")),
        )
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .join(Account, Account.id == JournalLine.account_id)
        .where(
            JournalEntry.user_id == user_id,
            JournalEntry.transaction_date >= period_start,
            JournalEntry.transaction_date < next_month_start,
            JournalLine.category_id.is_not(None),
            Account.user_id == user_id,
            Account.is_system.is_(True),
            Account.account_type == AccountType.EXPENSE,
            Account.currency == currency,
        )
        .group_by(JournalLine.category_id)
    )

    spent_by_cat: dict[uuid.UUID, Decimal] = {}
    for row in db.execute(stmt).all():
        cat_id: uuid.UUID | None = row[0]
        if cat_id is None:
            continue
        amount: Decimal = Decimal(row[1])
        spent_by_cat[cat_id] = amount
    return spent_by_cat


def _build_budget_item(
    budget: Budget,
    *,
    categories_by_id: dict[uuid.UUID, Category],
    children_by_parent: dict[uuid.UUID, list[uuid.UUID]],
    direct_spent: dict[uuid.UUID, Decimal],
) -> tuple[BudgetItemResponse, Decimal, Decimal]:
    category: Category = categories_by_id.get(budget.category_id, budget.category)
    is_parent: bool = category.parent_id is None
    parent_category: Category | None = (
        categories_by_id.get(category.parent_id)
        if category.parent_id is not None
        else None
    )

    spent: Decimal = direct_spent.get(category.id, Decimal("0"))
    if is_parent:
        for child_id in children_by_parent.get(category.id, []):
            spent += direct_spent.get(child_id, Decimal("0"))

    limit: Decimal = budget.amount
    remaining: Decimal = limit - spent
    item: BudgetItemResponse = BudgetItemResponse(
        id=budget.id,
        category_id=category.id,
        category_name=category.name,
        parent_category_id=category.parent_id,
        parent_category_name=(
            parent_category.name if parent_category is not None else None
        ),
        is_parent_category=is_parent,
        category_is_archived=category.is_archived,
        month=budget.month,
        currency=budget.currency,
        limit_amount=format_money(limit, budget.currency),
        spent_amount=format_money(spent, budget.currency),
        remaining_amount=format_money(remaining, budget.currency),
        percent_used=_compute_percent_used(spent, limit),
        status=_compute_budget_status(spent, limit),
        created_at=budget.created_at,
        updated_at=budget.updated_at,
    )
    return item, limit, spent


def list_monthly_budgets(
    db: Session,
    *,
    user: User,
    month: str | None = None,
) -> MonthlyBudgetsResponse:
    currency: str = _require_onboarded_currency(user)
    normalized_month: str
    period_start: date
    period_end: date
    next_month_start: date
    normalized_month, period_start, period_end, next_month_start = parse_month_range(
        month,
    )

    stmt: Select[Budget] = (
        select(Budget)
        .options(joinedload(Budget.category))
        .where(
            Budget.user_id == user.id,
            Budget.month == normalized_month,
            Budget.currency == currency,
        )
    )
    budgets: list[Budget] = list(db.scalars(stmt).all())

    if not budgets:
        return MonthlyBudgetsResponse(
            month=normalized_month,
            period_start=period_start,
            period_end=period_end,
            currency=currency,
            total_budgeted=format_money(Decimal("0"), currency),
            total_spent=format_money(Decimal("0"), currency),
            total_remaining=format_money(Decimal("0"), currency),
            percent_used="0.0",
            over_budget_count=0,
            budgets=[],
        )

    categories_by_id: dict[uuid.UUID, Category]
    children_by_parent: dict[uuid.UUID, list[uuid.UUID]]
    categories_by_id, children_by_parent = _load_expense_category_map(
        db,
        user_id=user.id,
    )
    direct_spent: dict[uuid.UUID, Decimal] = _load_direct_monthly_spending(
        db,
        user_id=user.id,
        currency=currency,
        period_start=period_start,
        next_month_start=next_month_start,
    )

    budgeted_cat_ids: set[uuid.UUID] = {budget.category_id for budget in budgets}
    items: list[BudgetItemResponse] = []
    total_budgeted: Decimal = Decimal("0")
    total_spent: Decimal = Decimal("0")
    over_budget_count: int = 0

    for budget in budgets:
        item: BudgetItemResponse
        limit: Decimal
        spent: Decimal
        item, limit, spent = _build_budget_item(
            budget,
            categories_by_id=categories_by_id,
            children_by_parent=children_by_parent,
            direct_spent=direct_spent,
        )
        items.append(item)
        if item.status is BudgetStatus.OVER_BUDGET:
            over_budget_count += 1

        # Avoid double-counting when both a parent and its subcategory are budgeted
        is_covered_by_parent_budget: bool = (
            item.parent_category_id is not None
            and item.parent_category_id in budgeted_cat_ids
        )
        if not is_covered_by_parent_budget:
            total_budgeted += limit
            total_spent += spent

    items.sort(
        key=lambda b: (
            (b.parent_category_name or b.category_name).lower(),
            b.parent_category_id is not None,
            b.category_name.lower(),
        ),
    )

    total_remaining: Decimal = total_budgeted - total_spent
    return MonthlyBudgetsResponse(
        month=normalized_month,
        period_start=period_start,
        period_end=period_end,
        currency=currency,
        total_budgeted=format_money(total_budgeted, currency),
        total_spent=format_money(total_spent, currency),
        total_remaining=format_money(total_remaining, currency),
        percent_used=_compute_percent_used(total_spent, total_budgeted),
        over_budget_count=over_budget_count,
        budgets=items,
    )


def _hydrate_single_budget(
    db: Session,
    *,
    user_id: uuid.UUID,
    budget: Budget,
) -> BudgetItemResponse:
    _, period_start, _, next_month_start = parse_month_range(budget.month)
    categories_by_id: dict[uuid.UUID, Category]
    children_by_parent: dict[uuid.UUID, list[uuid.UUID]]
    categories_by_id, children_by_parent = _load_expense_category_map(
        db,
        user_id=user_id,
    )
    direct_spent: dict[uuid.UUID, Decimal] = _load_direct_monthly_spending(
        db,
        user_id=user_id,
        currency=budget.currency,
        period_start=period_start,
        next_month_start=next_month_start,
    )
    item: BudgetItemResponse
    item, _, _ = _build_budget_item(
        budget,
        categories_by_id=categories_by_id,
        children_by_parent=children_by_parent,
        direct_spent=direct_spent,
    )
    return item


def create_budget(
    db: Session,
    *,
    user: User,
    payload: CreateBudgetRequest,
) -> BudgetItemResponse:
    currency: str = _require_onboarded_currency(user)

    cat_stmt: Select[Category] = select(Category).where(
        Category.id == payload.category_id,
        Category.user_id == user.id,
    )
    category: Category | None = db.scalar(cat_stmt)
    if category is None:
        raise AppError(
            status_code=HTTPStatus.NOT_FOUND,
            code="category_not_found",
            message="Category not found.",
        )
    if category.is_archived:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="category_archived",
            message="Cannot create a budget for an archived category.",
        )
    if CategoryKind(category.kind) is not CategoryKind.EXPENSE:
        raise AppError(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            code="category_kind_mismatch",
            message="Budgets can only be set on expense categories.",
        )

    try:
        amount: Decimal = validate_money_precision(payload.amount, currency)
    except ValueError as exc:
        raise AppError(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            code="validation_error",
            message="Request validation failed.",
            details=[
                ValidationErrorItem(
                    field="body.amount",
                    message=str(exc),
                    type="value_error",
                ),
            ],
        ) from exc

    existing_stmt: Select[uuid.UUID] = (
        select(Budget.id)
        .where(
            Budget.user_id == user.id,
            Budget.category_id == category.id,
            Budget.month == payload.month,
        )
        .limit(1)
    )
    if db.scalar(existing_stmt) is not None:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="budget_already_exists",
            message="A budget for this category and month already exists.",
        )

    budget: Budget = Budget(
        user_id=user.id,
        category_id=category.id,
        month=payload.month,
        currency=currency,
        amount=amount,
    )
    db.add(budget)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="budget_already_exists",
            message="A budget for this category and month already exists.",
        ) from exc

    hydrated: Budget = _get_user_budget(db, user_id=user.id, budget_id=budget.id)
    return _hydrate_single_budget(db, user_id=user.id, budget=hydrated)


def update_budget(
    db: Session,
    *,
    user: User,
    budget_id: uuid.UUID,
    payload: UpdateBudgetRequest,
) -> BudgetItemResponse:
    _require_onboarded_currency(user)
    budget: Budget = _get_user_budget(db, user_id=user.id, budget_id=budget_id)

    try:
        amount: Decimal = validate_money_precision(payload.amount, budget.currency)
    except ValueError as exc:
        raise AppError(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            code="validation_error",
            message="Request validation failed.",
            details=[
                ValidationErrorItem(
                    field="body.amount",
                    message=str(exc),
                    type="value_error",
                ),
            ],
        ) from exc

    budget.amount = amount
    db.commit()
    db.refresh(budget)
    return _hydrate_single_budget(db, user_id=user.id, budget=budget)


def delete_budget(
    db: Session,
    *,
    user: User,
    budget_id: uuid.UUID,
) -> None:
    _require_onboarded_currency(user)
    budget: Budget = _get_user_budget(db, user_id=user.id, budget_id=budget_id)
    db.delete(budget)
    db.commit()


def copy_previous_month_budgets(
    db: Session,
    *,
    user: User,
    target_month: str,
) -> CopyPreviousBudgetsResponse:
    currency: str = _require_onboarded_currency(user)
    source_month: str = get_previous_month(target_month)

    source_stmt: Select[Budget] = (
        select(Budget)
        .options(joinedload(Budget.category))
        .where(
            Budget.user_id == user.id,
            Budget.month == source_month,
            Budget.currency == currency,
        )
    )
    source_budgets: list[Budget] = list(db.scalars(source_stmt).all())
    if not source_budgets:
        return CopyPreviousBudgetsResponse(
            source_month=source_month,
            target_month=target_month,
            created_count=0,
            skipped_count=0,
        )

    existing_target_stmt: Select[uuid.UUID] = select(Budget.category_id).where(
        Budget.user_id == user.id,
        Budget.month == target_month,
    )
    existing_target_cat_ids: set[uuid.UUID] = set(
        db.scalars(existing_target_stmt).all(),
    )

    new_budgets: list[Budget] = []
    skipped_count: int = 0
    for src in source_budgets:
        if (
            src.category_id in existing_target_cat_ids
            or src.category.is_archived
            or CategoryKind(src.category.kind) is not CategoryKind.EXPENSE
        ):
            skipped_count += 1
            continue
        new_budgets.append(
            Budget(
                user_id=user.id,
                category_id=src.category_id,
                month=target_month,
                currency=currency,
                amount=src.amount,
            ),
        )

    if new_budgets:
        db.add_all(new_budgets)
        db.commit()

    return CopyPreviousBudgetsResponse(
        source_month=source_month,
        target_month=target_month,
        created_count=len(new_budgets),
        skipped_count=skipped_count,
    )
