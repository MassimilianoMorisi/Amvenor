import uuid
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal
from http import HTTPStatus
from typing import Final

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.sql import Select

from app.core.errors import AppError, ValidationErrorItem
from app.core.money import format_money, validate_money_precision
from app.models.account import Account
from app.models.goal import SavingsGoal, SavingsGoalContribution
from app.models.user import User
from app.schemas.goal import (
    CreateGoalContributionRequest,
    CreateGoalRequest,
    GoalContributionResponse,
    GoalStatus,
    SavingsGoalDetailResponse,
    SavingsGoalListResponse,
    SavingsGoalResponse,
    UpdateGoalRequest,
)

PERCENT_QUANTIZER: Final[Decimal] = Decimal("0.1")
HUNDRED: Final[Decimal] = Decimal("100")


def _compute_percent_complete(saved: Decimal, target: Decimal) -> str:
    if target <= Decimal("0") or saved <= Decimal("0"):
        return "0.0"
    raw_percent: Decimal = (saved * HUNDRED) / target
    quantized: Decimal = raw_percent.quantize(
        PERCENT_QUANTIZER,
        rounding=ROUND_HALF_EVEN,
    )
    if quantized == Decimal("0"):
        quantized = Decimal("0.0")
    return f"{quantized:f}"


def _require_onboarded_currency(user: User) -> str:
    if user.base_currency is None:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="onboarding_required",
            message="Complete onboarding and select a base currency first.",
        )
    return user.base_currency


def _validate_linked_account(
    db: Session,
    *,
    user_id: uuid.UUID,
    account_id: uuid.UUID,
    currency: str,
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
    if account.is_archived:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="account_archived",
            message="Cannot link an archived account to a savings goal.",
        )
    if account.currency != currency:
        raise AppError(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            code="currency_mismatch",
            message="Linked account currency must match goal currency.",
        )
    return account


def _lock_user_goal(
    db: Session,
    *,
    user_id: uuid.UUID,
    goal_id: uuid.UUID,
) -> SavingsGoal:
    stmt: Select[SavingsGoal] = (
        select(SavingsGoal)
        .where(
            SavingsGoal.id == goal_id,
            SavingsGoal.user_id == user_id,
        )
        .with_for_update()
    )
    goal: SavingsGoal | None = db.scalar(stmt)
    if goal is None:
        raise AppError(
            status_code=HTTPStatus.NOT_FOUND,
            code="goal_not_found",
            message="Savings goal not found.",
        )
    return goal


def _load_hydrated_goal(
    db: Session,
    *,
    user_id: uuid.UUID,
    goal_id: uuid.UUID,
) -> SavingsGoal:
    stmt: Select[SavingsGoal] = (
        select(SavingsGoal)
        .options(joinedload(SavingsGoal.linked_account))
        .where(
            SavingsGoal.id == goal_id,
            SavingsGoal.user_id == user_id,
        )
    )
    goal: SavingsGoal | None = db.scalar(stmt)
    if goal is None:
        raise AppError(
            status_code=HTTPStatus.NOT_FOUND,
            code="goal_not_found",
            message="Savings goal not found.",
        )
    return goal


def _load_goal_totals(
    db: Session,
    *,
    user_id: uuid.UUID,
    goal_ids: list[uuid.UUID],
) -> dict[uuid.UUID, tuple[Decimal, int]]:
    if not goal_ids:
        return {}

    stmt = (
        select(
            SavingsGoalContribution.goal_id,
            func.coalesce(func.sum(SavingsGoalContribution.amount), Decimal("0")),
            func.count(SavingsGoalContribution.id),
        )
        .where(
            SavingsGoalContribution.user_id == user_id,
            SavingsGoalContribution.goal_id.in_(goal_ids),
        )
        .group_by(SavingsGoalContribution.goal_id)
    )
    totals: dict[uuid.UUID, tuple[Decimal, int]] = {}
    for row in db.execute(stmt).all():
        gid: uuid.UUID = row[0]
        total_amount: Decimal = Decimal(row[1])
        count: int = int(row[2])
        totals[gid] = (total_amount, count)
    return totals


def _get_goal_current_balance(
    db: Session,
    *,
    user_id: uuid.UUID,
    goal_id: uuid.UUID,
) -> Decimal:
    stmt = select(
        func.coalesce(func.sum(SavingsGoalContribution.amount), Decimal("0")),
    ).where(
        SavingsGoalContribution.user_id == user_id,
        SavingsGoalContribution.goal_id == goal_id,
    )
    raw: Decimal | None = db.scalar(stmt)
    return Decimal(raw) if raw is not None else Decimal("0")


def _to_contribution_response(
    contribution: SavingsGoalContribution,
) -> GoalContributionResponse:
    return GoalContributionResponse(
        id=contribution.id,
        goal_id=contribution.goal_id,
        contribution_date=contribution.contribution_date,
        amount=format_money(contribution.amount, contribution.currency),
        currency=contribution.currency,
        note=contribution.note,
        created_at=contribution.created_at,
    )


def _to_goal_response(
    goal: SavingsGoal,
    *,
    saved_amount: Decimal,
    contributions_count: int,
) -> SavingsGoalResponse:
    target: Decimal = goal.target_amount
    remaining: Decimal = max(target - saved_amount, Decimal("0"))
    status: GoalStatus = (
        GoalStatus.COMPLETED if saved_amount >= target else GoalStatus.IN_PROGRESS
    )
    return SavingsGoalResponse(
        id=goal.id,
        name=goal.name,
        target_amount=format_money(target, goal.currency),
        current_amount=format_money(saved_amount, goal.currency),
        remaining_amount=format_money(remaining, goal.currency),
        percent_complete=_compute_percent_complete(saved_amount, target),
        status=status,
        currency=goal.currency,
        target_date=goal.target_date,
        linked_account_id=goal.linked_account_id,
        linked_account_name=(
            goal.linked_account.name if goal.linked_account is not None else None
        ),
        notes=goal.notes,
        is_archived=goal.is_archived,
        contributions_count=contributions_count,
        created_at=goal.created_at,
        updated_at=goal.updated_at,
    )


def list_goals(
    db: Session,
    *,
    user: User,
    include_archived: bool = False,
) -> SavingsGoalListResponse:
    currency: str = _require_onboarded_currency(user)

    stmt: Select[SavingsGoal] = (
        select(SavingsGoal)
        .options(joinedload(SavingsGoal.linked_account))
        .where(
            SavingsGoal.user_id == user.id,
            SavingsGoal.currency == currency,
        )
    )
    if not include_archived:
        stmt = stmt.where(SavingsGoal.is_archived.is_(False))
    stmt = stmt.order_by(
        SavingsGoal.is_archived.asc(),
        SavingsGoal.target_date.is_(None).asc(),
        SavingsGoal.target_date.asc(),
        SavingsGoal.created_at.asc(),
    )

    goals: list[SavingsGoal] = list(db.scalars(stmt).all())
    totals_by_goal: dict[uuid.UUID, tuple[Decimal, int]] = _load_goal_totals(
        db,
        user_id=user.id,
        goal_ids=[goal.id for goal in goals],
    )

    responses: list[SavingsGoalResponse] = []
    total_target: Decimal = Decimal("0")
    total_saved: Decimal = Decimal("0")
    total_remaining: Decimal = Decimal("0")
    active_count: int = 0
    completed_count: int = 0

    for goal in goals:
        saved: Decimal
        count: int
        saved, count = totals_by_goal.get(goal.id, (Decimal("0"), 0))
        item: SavingsGoalResponse = _to_goal_response(
            goal,
            saved_amount=saved,
            contributions_count=count,
        )
        responses.append(item)
        if not goal.is_archived:
            active_count += 1
            total_target += goal.target_amount
            total_saved += saved
            total_remaining += max(goal.target_amount - saved, Decimal("0"))
            if item.status is GoalStatus.COMPLETED:
                completed_count += 1

    return SavingsGoalListResponse(
        currency=currency,
        total_target=format_money(total_target, currency),
        total_saved=format_money(total_saved, currency),
        total_remaining=format_money(total_remaining, currency),
        percent_complete=_compute_percent_complete(total_saved, total_target),
        active_count=active_count,
        completed_count=completed_count,
        goals=responses,
    )


def get_goal_detail(
    db: Session,
    *,
    user: User,
    goal_id: uuid.UUID,
) -> SavingsGoalDetailResponse:
    _require_onboarded_currency(user)
    goal: SavingsGoal = _load_hydrated_goal(
        db,
        user_id=user.id,
        goal_id=goal_id,
    )
    contrib_stmt: Select[SavingsGoalContribution] = (
        select(SavingsGoalContribution)
        .where(
            SavingsGoalContribution.goal_id == goal.id,
            SavingsGoalContribution.user_id == user.id,
        )
        .order_by(
            SavingsGoalContribution.contribution_date.desc(),
            SavingsGoalContribution.created_at.desc(),
            SavingsGoalContribution.id.desc(),
        )
    )
    contributions: list[SavingsGoalContribution] = list(
        db.scalars(contrib_stmt).all(),
    )
    saved_amount: Decimal = sum(
        (c.amount for c in contributions),
        Decimal("0"),
    )
    base_response: SavingsGoalResponse = _to_goal_response(
        goal,
        saved_amount=saved_amount,
        contributions_count=len(contributions),
    )
    return SavingsGoalDetailResponse(
        **base_response.model_dump(),
        contributions=[_to_contribution_response(c) for c in contributions],
    )


def create_goal(
    db: Session,
    *,
    user: User,
    payload: CreateGoalRequest,
) -> SavingsGoalResponse:
    currency: str = _require_onboarded_currency(user)

    try:
        target_amount: Decimal = validate_money_precision(
            payload.target_amount,
            currency,
        )
    except ValueError as exc:
        raise AppError(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            code="validation_error",
            message="Request validation failed.",
            details=[
                ValidationErrorItem(
                    field="body.target_amount",
                    message=str(exc),
                    type="value_error",
                ),
            ],
        ) from exc

    if payload.linked_account_id is not None:
        _validate_linked_account(
            db,
            user_id=user.id,
            account_id=payload.linked_account_id,
            currency=currency,
        )

    goal: SavingsGoal = SavingsGoal(
        user_id=user.id,
        linked_account_id=payload.linked_account_id,
        name=payload.name,
        target_amount=target_amount,
        currency=currency,
        target_date=payload.target_date,
        notes=payload.notes,
        is_archived=False,
    )
    db.add(goal)
    db.commit()

    hydrated: SavingsGoal = _load_hydrated_goal(
        db,
        user_id=user.id,
        goal_id=goal.id,
    )
    return _to_goal_response(
        hydrated,
        saved_amount=Decimal("0"),
        contributions_count=0,
    )


def update_goal(
    db: Session,
    *,
    user: User,
    goal_id: uuid.UUID,
    payload: UpdateGoalRequest,
) -> SavingsGoalResponse:
    _require_onboarded_currency(user)
    goal: SavingsGoal = _lock_user_goal(
        db,
        user_id=user.id,
        goal_id=goal_id,
    )
    fields_set: set[str] = payload.model_fields_set
    if not fields_set:
        hydrated_unchanged: SavingsGoal = _load_hydrated_goal(
            db,
            user_id=user.id,
            goal_id=goal.id,
        )
        totals_unchanged: dict[uuid.UUID, tuple[Decimal, int]] = _load_goal_totals(
            db,
            user_id=user.id,
            goal_ids=[goal.id],
        )
        saved_unchanged, count_unchanged = totals_unchanged.get(
            goal.id,
            (Decimal("0"), 0),
        )
        return _to_goal_response(
            hydrated_unchanged,
            saved_amount=saved_unchanged,
            contributions_count=count_unchanged,
        )

    if "name" in fields_set:
        if payload.name is None:
            raise AppError(
                status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                code="validation_error",
                message="Request validation failed.",
                details=[
                    ValidationErrorItem(
                        field="body.name",
                        message="Goal name cannot be null.",
                        type="value_error",
                    ),
                ],
            )
        goal.name = payload.name

    if "target_amount" in fields_set:
        if payload.target_amount is None:
            raise AppError(
                status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                code="validation_error",
                message="Request validation failed.",
                details=[
                    ValidationErrorItem(
                        field="body.target_amount",
                        message="Target amount cannot be null.",
                        type="value_error",
                    ),
                ],
            )
        try:
            goal.target_amount = validate_money_precision(
                payload.target_amount,
                goal.currency,
            )
        except ValueError as exc:
            raise AppError(
                status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                code="validation_error",
                message="Request validation failed.",
                details=[
                    ValidationErrorItem(
                        field="body.target_amount",
                        message=str(exc),
                        type="value_error",
                    ),
                ],
            ) from exc

    if "linked_account_id" in fields_set:
        if payload.linked_account_id is not None:
            _validate_linked_account(
                db,
                user_id=user.id,
                account_id=payload.linked_account_id,
                currency=goal.currency,
            )
        goal.linked_account_id = payload.linked_account_id

    if "target_date" in fields_set:
        goal.target_date = payload.target_date
    if "notes" in fields_set:
        goal.notes = payload.notes
    if "is_archived" in fields_set:
        if payload.is_archived is None:
            raise AppError(
                status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                code="validation_error",
                message="Request validation failed.",
                details=[
                    ValidationErrorItem(
                        field="body.is_archived",
                        message="Archive flag cannot be null.",
                        type="value_error",
                    ),
                ],
            )
        goal.is_archived = payload.is_archived

    db.commit()

    hydrated: SavingsGoal = _load_hydrated_goal(
        db,
        user_id=user.id,
        goal_id=goal.id,
    )
    totals: dict[uuid.UUID, tuple[Decimal, int]] = _load_goal_totals(
        db,
        user_id=user.id,
        goal_ids=[goal.id],
    )
    saved_amount, count = totals.get(goal.id, (Decimal("0"), 0))
    return _to_goal_response(
        hydrated,
        saved_amount=saved_amount,
        contributions_count=count,
    )


def delete_goal(
    db: Session,
    *,
    user: User,
    goal_id: uuid.UUID,
) -> None:
    _require_onboarded_currency(user)
    goal: SavingsGoal = _lock_user_goal(
        db,
        user_id=user.id,
        goal_id=goal_id,
    )
    db.delete(goal)
    db.commit()


def add_goal_contribution(
    db: Session,
    *,
    user: User,
    goal_id: uuid.UUID,
    payload: CreateGoalContributionRequest,
) -> SavingsGoalDetailResponse:
    _require_onboarded_currency(user)
    goal: SavingsGoal = _lock_user_goal(
        db,
        user_id=user.id,
        goal_id=goal_id,
    )
    if goal.is_archived:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="goal_archived",
            message="Restore this savings goal before recording contributions.",
        )

    try:
        amount: Decimal = validate_money_precision(payload.amount, goal.currency)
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

    current_balance: Decimal = _get_goal_current_balance(
        db,
        user_id=user.id,
        goal_id=goal.id,
    )
    if current_balance + amount < Decimal("0"):
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="insufficient_goal_balance",
            message="Withdrawal exceeds the current saved amount for this goal.",
        )

    contribution_date: date = payload.contribution_date or date.today()
    contribution: SavingsGoalContribution = SavingsGoalContribution(
        goal_id=goal.id,
        user_id=user.id,
        contribution_date=contribution_date,
        amount=amount,
        currency=goal.currency,
        note=payload.note,
    )
    db.add(contribution)
    db.commit()

    return get_goal_detail(db, user=user, goal_id=goal.id)


def delete_goal_contribution(
    db: Session,
    *,
    user: User,
    goal_id: uuid.UUID,
    contribution_id: uuid.UUID,
) -> None:
    _require_onboarded_currency(user)
    goal: SavingsGoal = _lock_user_goal(
        db,
        user_id=user.id,
        goal_id=goal_id,
    )
    if goal.is_archived:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="goal_archived",
            message="Restore this savings goal before modifying contributions.",
        )

    contrib_stmt: Select[SavingsGoalContribution] = select(
        SavingsGoalContribution,
    ).where(
        SavingsGoalContribution.id == contribution_id,
        SavingsGoalContribution.goal_id == goal.id,
        SavingsGoalContribution.user_id == user.id,
    )
    contribution: SavingsGoalContribution | None = db.scalar(contrib_stmt)
    if contribution is None:
        raise AppError(
            status_code=HTTPStatus.NOT_FOUND,
            code="goal_contribution_not_found",
            message="Goal contribution not found.",
        )

    current_balance: Decimal = _get_goal_current_balance(
        db,
        user_id=user.id,
        goal_id=goal.id,
    )
    if current_balance - contribution.amount < Decimal("0"):
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="insufficient_goal_balance",
            message=(
                "Deleting this contribution would make the goal balance negative."
            ),
        )

    db.delete(contribution)
    db.commit()
