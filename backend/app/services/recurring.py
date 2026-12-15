import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from http import HTTPStatus
from typing import Final

from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.sql import Select

from app.core.dates import advance_recurring_date
from app.core.errors import AppError, ValidationErrorItem
from app.core.money import format_money, validate_money_precision
from app.models.account import Account
from app.models.category import Category, CategoryKind
from app.models.ledger import JournalEntry
from app.models.recurring import (
    RecurrenceFrequency,
    RecurringOccurrence,
    RecurringOccurrenceStatus,
    RecurringRule,
)
from app.models.user import User
from app.schemas.recurring import (
    CreateRecurringRuleRequest,
    PostNextOccurrenceResponse,
    ProcessDueResponse,
    RecurringProcessFailure,
    RecurringRuleListResponse,
    RecurringRuleResponse,
    UpdateRecurringRuleRequest,
)
from app.schemas.transaction import (
    TransactionPayload,
    TransactionResponse,
    TransactionType,
)
from app.services.transaction import (
    load_transaction_response,
    stage_manual_transaction,
)

MAX_OCCURRENCES_PER_PROCESS: Final[int] = 200


@dataclass(frozen=True)
class _OccurrenceStats:
    count: int
    last_date: date | None
    last_status: RecurringOccurrenceStatus | None


def _require_onboarded_currency(user: User) -> str:
    if user.base_currency is None:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="onboarding_required",
            message="Complete onboarding and select a base currency first.",
        )
    return user.base_currency


def _get_active_money_account(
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
    if account.is_archived:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="account_archived",
            message="Cannot use an archived account in a recurring rule.",
        )
    return account


def _get_active_category(
    db: Session,
    *,
    user_id: uuid.UUID,
    category_id: uuid.UUID,
    expected_kind: CategoryKind,
) -> Category:
    stmt: Select[Category] = select(Category).where(
        Category.id == category_id,
        Category.user_id == user_id,
    )
    category: Category | None = db.scalar(stmt)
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
            message="Cannot use an archived category in a recurring rule.",
        )
    if CategoryKind(category.kind) is not expected_kind:
        raise AppError(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            code="category_kind_mismatch",
            message=f"Category must be of kind {expected_kind.value!r}.",
        )
    return category


def _lock_user_rule(
    db: Session,
    *,
    user_id: uuid.UUID,
    rule_id: uuid.UUID,
) -> RecurringRule:
    stmt: Select[RecurringRule] = (
        select(RecurringRule)
        .where(
            RecurringRule.id == rule_id,
            RecurringRule.user_id == user_id,
        )
        .with_for_update()
    )
    rule: RecurringRule | None = db.scalar(stmt)
    if rule is None:
        raise AppError(
            status_code=HTTPStatus.NOT_FOUND,
            code="recurring_rule_not_found",
            message="Recurring rule not found.",
        )
    return rule


def _load_hydrated_rule(
    db: Session,
    *,
    user_id: uuid.UUID,
    rule_id: uuid.UUID,
) -> RecurringRule:
    stmt: Select[RecurringRule] = (
        select(RecurringRule)
        .options(
            joinedload(RecurringRule.account),
            joinedload(RecurringRule.destination_account),
            joinedload(RecurringRule.category),
        )
        .where(
            RecurringRule.id == rule_id,
            RecurringRule.user_id == user_id,
        )
    )
    rule: RecurringRule | None = db.scalar(stmt)
    if rule is None:
        raise AppError(
            status_code=HTTPStatus.NOT_FOUND,
            code="recurring_rule_not_found",
            message="Recurring rule not found.",
        )
    return rule


def _load_occurrence_stats(
    db: Session,
    *,
    user_id: uuid.UUID,
    rule_ids: list[uuid.UUID],
) -> dict[uuid.UUID, _OccurrenceStats]:
    if not rule_ids:
        return {}

    agg_stmt = (
        select(
            RecurringOccurrence.rule_id,
            func.count(RecurringOccurrence.id),
            func.max(RecurringOccurrence.scheduled_date),
        )
        .where(
            RecurringOccurrence.user_id == user_id,
            RecurringOccurrence.rule_id.in_(rule_ids),
        )
        .group_by(RecurringOccurrence.rule_id)
    )
    counts_by_rule: dict[uuid.UUID, int] = {}
    latest_date_by_rule: dict[uuid.UUID, date] = {}
    for row in db.execute(agg_stmt).all():
        row_rule_id: uuid.UUID = row[0]
        counts_by_rule[row_rule_id] = int(row[1])
        latest_date: date | None = row[2]
        if latest_date is not None:
            latest_date_by_rule[row_rule_id] = latest_date

    latest_status_by_rule: dict[uuid.UUID, RecurringOccurrenceStatus] = {}
    if latest_date_by_rule:
        latest_pairs: list[tuple[uuid.UUID, date]] = list(
            latest_date_by_rule.items(),
        )
        latest_stmt: Select[RecurringOccurrence] = select(RecurringOccurrence).where(
            RecurringOccurrence.user_id == user_id,
            tuple_(
                RecurringOccurrence.rule_id,
                RecurringOccurrence.scheduled_date,
            ).in_(latest_pairs),
        )
        for occ in db.scalars(latest_stmt).all():
            latest_status_by_rule[occ.rule_id] = RecurringOccurrenceStatus(occ.status)

    stats: dict[uuid.UUID, _OccurrenceStats] = {}
    for rid in rule_ids:
        stats[rid] = _OccurrenceStats(
            count=counts_by_rule.get(rid, 0),
            last_date=latest_date_by_rule.get(rid),
            last_status=latest_status_by_rule.get(rid),
        )
    return stats


def _to_rule_response(
    rule: RecurringRule,
    *,
    stats: _OccurrenceStats,
    as_of_date: date,
) -> RecurringRuleResponse:
    is_due: bool = (
        rule.is_active
        and rule.next_run_date is not None
        and rule.next_run_date <= as_of_date
    )
    return RecurringRuleResponse(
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
        category_name=rule.category.name if rule.category is not None else None,
        frequency=RecurrenceFrequency(rule.frequency),
        interval=rule.interval,
        start_date=rule.start_date,
        end_date=rule.end_date,
        next_run_date=rule.next_run_date,
        is_active=rule.is_active,
        is_due=is_due,
        occurrences_count=stats.count,
        last_occurrence_date=stats.last_date,
        last_occurrence_status=stats.last_status,
        created_at=rule.created_at,
        updated_at=rule.updated_at,
    )


def _compute_following_run_date(
    rule: RecurringRule,
    *,
    from_date: date,
) -> date | None:
    candidate: date = advance_recurring_date(
        start_date=rule.start_date,
        current_date=from_date,
        frequency=RecurrenceFrequency(rule.frequency),
        interval=rule.interval,
    )
    if rule.end_date is not None and candidate > rule.end_date:
        return None
    return candidate


def _occurrence_exists(
    db: Session,
    *,
    rule_id: uuid.UUID,
    scheduled_date: date,
) -> bool:
    stmt: Select[uuid.UUID] = (
        select(RecurringOccurrence.id)
        .where(
            RecurringOccurrence.rule_id == rule_id,
            RecurringOccurrence.scheduled_date == scheduled_date,
        )
        .limit(1)
    )
    return db.scalar(stmt) is not None


def _stage_rule_occurrence(
    db: Session,
    *,
    user: User,
    rule: RecurringRule,
    scheduled_date: date,
) -> JournalEntry:
    normalized_amount: Decimal = Decimal(format_money(rule.amount, rule.currency))
    payload: TransactionPayload = TransactionPayload(
        transaction_type=TransactionType(rule.transaction_type),
        transaction_date=scheduled_date,
        amount=normalized_amount,
        description=rule.description,
        notes=rule.notes,
        account_id=rule.account_id,
        destination_account_id=rule.destination_account_id,
        category_id=rule.category_id,
    )
    entry: JournalEntry = stage_manual_transaction(
        db,
        user=user,
        payload=payload,
    )
    occurrence: RecurringOccurrence = RecurringOccurrence(
        rule_id=rule.id,
        user_id=user.id,
        scheduled_date=scheduled_date,
        status=RecurringOccurrenceStatus.POSTED,
        journal_entry_id=entry.id,
    )
    db.add(occurrence)
    db.flush()
    return entry


def count_due_recurring_rules(
    db: Session,
    *,
    user_id: uuid.UUID,
    as_of_date: date | None = None,
) -> int:
    effective_date: date = as_of_date or date.today()
    stmt = select(func.count(RecurringRule.id)).where(
        RecurringRule.user_id == user_id,
        RecurringRule.is_active.is_(True),
        RecurringRule.next_run_date.is_not(None),
        RecurringRule.next_run_date <= effective_date,
    )
    count: int | None = db.scalar(stmt)
    return int(count or 0)


def list_recurring_rules(
    db: Session,
    *,
    user: User,
    include_inactive: bool = False,
    as_of_date: date | None = None,
) -> RecurringRuleListResponse:
    _require_onboarded_currency(user)
    effective_date: date = as_of_date or date.today()

    stmt: Select[RecurringRule] = (
        select(RecurringRule)
        .options(
            joinedload(RecurringRule.account),
            joinedload(RecurringRule.destination_account),
            joinedload(RecurringRule.category),
        )
        .where(RecurringRule.user_id == user.id)
    )
    if not include_inactive:
        stmt = stmt.where(RecurringRule.is_active.is_(True))
    stmt = stmt.order_by(
        RecurringRule.is_active.desc(),
        RecurringRule.next_run_date.is_(None).asc(),
        RecurringRule.next_run_date.asc(),
        RecurringRule.created_at.asc(),
    )

    rules: list[RecurringRule] = list(db.scalars(stmt).all())
    stats_by_rule: dict[uuid.UUID, _OccurrenceStats] = _load_occurrence_stats(
        db,
        user_id=user.id,
        rule_ids=[rule.id for rule in rules],
    )
    due_count: int = count_due_recurring_rules(
        db,
        user_id=user.id,
        as_of_date=effective_date,
    )
    empty_stats: _OccurrenceStats = _OccurrenceStats(
        count=0,
        last_date=None,
        last_status=None,
    )
    return RecurringRuleListResponse(
        as_of_date=effective_date,
        due_count=due_count,
        rules=[
            _to_rule_response(
                rule,
                stats=stats_by_rule.get(rule.id, empty_stats),
                as_of_date=effective_date,
            )
            for rule in rules
        ],
    )


def get_recurring_rule(
    db: Session,
    *,
    user: User,
    rule_id: uuid.UUID,
) -> RecurringRuleResponse:
    _require_onboarded_currency(user)
    rule: RecurringRule = _load_hydrated_rule(
        db,
        user_id=user.id,
        rule_id=rule_id,
    )
    stats_by_rule: dict[uuid.UUID, _OccurrenceStats] = _load_occurrence_stats(
        db,
        user_id=user.id,
        rule_ids=[rule.id],
    )
    return _to_rule_response(
        rule,
        stats=stats_by_rule[rule.id],
        as_of_date=date.today(),
    )


def create_recurring_rule(
    db: Session,
    *,
    user: User,
    payload: CreateRecurringRuleRequest,
) -> RecurringRuleResponse:
    _require_onboarded_currency(user)

    primary_account: Account = _get_active_money_account(
        db,
        user_id=user.id,
        account_id=payload.account_id,
    )
    currency: str = primary_account.currency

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

    if payload.transaction_type is TransactionType.TRANSFER:
        assert payload.destination_account_id is not None
        dest_account: Account = _get_active_money_account(
            db,
            user_id=user.id,
            account_id=payload.destination_account_id,
        )
        if dest_account.currency != currency:
            raise AppError(
                status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                code="currency_mismatch",
                message="Cross-currency transfers are not supported in MVP.",
            )
    else:
        assert payload.category_id is not None
        expected_kind: CategoryKind = (
            CategoryKind.INCOME
            if payload.transaction_type is TransactionType.INCOME
            else CategoryKind.EXPENSE
        )
        _get_active_category(
            db,
            user_id=user.id,
            category_id=payload.category_id,
            expected_kind=expected_kind,
        )

    rule: RecurringRule = RecurringRule(
        user_id=user.id,
        transaction_type=payload.transaction_type,
        amount=amount,
        currency=currency,
        description=payload.description,
        notes=payload.notes,
        account_id=payload.account_id,
        destination_account_id=payload.destination_account_id,
        category_id=payload.category_id,
        frequency=payload.frequency,
        interval=payload.interval,
        start_date=payload.start_date,
        end_date=payload.end_date,
        next_run_date=payload.start_date,
        is_active=True,
    )
    db.add(rule)
    db.commit()

    hydrated: RecurringRule = _load_hydrated_rule(
        db,
        user_id=user.id,
        rule_id=rule.id,
    )
    return _to_rule_response(
        hydrated,
        stats=_OccurrenceStats(count=0, last_date=None, last_status=None),
        as_of_date=date.today(),
    )


def update_recurring_rule(
    db: Session,
    *,
    user: User,
    rule_id: uuid.UUID,
    payload: UpdateRecurringRuleRequest,
) -> RecurringRuleResponse:
    _require_onboarded_currency(user)
    rule: RecurringRule = _lock_user_rule(
        db,
        user_id=user.id,
        rule_id=rule_id,
    )
    fields_set: set[str] = payload.model_fields_set
    if not fields_set:
        return get_recurring_rule(db, user=user, rule_id=rule.id)

    tx_type: TransactionType = TransactionType(rule.transaction_type)

    next_account_id: uuid.UUID = (
        payload.account_id
        if "account_id" in fields_set and payload.account_id is not None
        else rule.account_id
    )
    if "account_id" in fields_set:
        if payload.account_id is None:
            raise AppError(
                status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                code="validation_error",
                message="Request validation failed.",
                details=[
                    ValidationErrorItem(
                        field="body.account_id",
                        message="Account cannot be null.",
                        type="value_error",
                    ),
                ],
            )
        account: Account = _get_active_money_account(
            db,
            user_id=user.id,
            account_id=payload.account_id,
        )
        if account.currency != rule.currency:
            raise AppError(
                status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                code="currency_mismatch",
                message="Account currency must match recurring rule currency.",
            )

    next_dest_id: uuid.UUID | None = rule.destination_account_id
    if "destination_account_id" in fields_set:
        if tx_type is not TransactionType.TRANSFER:
            if payload.destination_account_id is not None:
                raise AppError(
                    status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                    code="validation_error",
                    message="Request validation failed.",
                    details=[
                        ValidationErrorItem(
                            field="body.destination_account_id",
                            message=(
                                "Only transfer rules can specify "
                                "destination_account_id."
                            ),
                            type="value_error",
                        ),
                    ],
                )
        else:
            if payload.destination_account_id is None:
                raise AppError(
                    status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                    code="validation_error",
                    message="Request validation failed.",
                    details=[
                        ValidationErrorItem(
                            field="body.destination_account_id",
                            message=(
                                "Transfer rules require a destination_account_id."
                            ),
                            type="value_error",
                        ),
                    ],
                )
            dest_acc: Account = _get_active_money_account(
                db,
                user_id=user.id,
                account_id=payload.destination_account_id,
            )
            if dest_acc.currency != rule.currency:
                raise AppError(
                    status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                    code="currency_mismatch",
                    message="Cross-currency transfers are not supported in MVP.",
                )
            next_dest_id = payload.destination_account_id

    if tx_type is TransactionType.TRANSFER and next_dest_id == next_account_id:
        raise AppError(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            code="validation_error",
            message="Request validation failed.",
            details=[
                ValidationErrorItem(
                    field="body.destination_account_id",
                    message="Source and destination accounts must be different.",
                    type="value_error",
                ),
            ],
        )

    next_category_id: uuid.UUID | None = rule.category_id
    if "category_id" in fields_set:
        if tx_type is TransactionType.TRANSFER:
            if payload.category_id is not None:
                raise AppError(
                    status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                    code="validation_error",
                    message="Request validation failed.",
                    details=[
                        ValidationErrorItem(
                            field="body.category_id",
                            message="Transfer rules cannot have a category.",
                            type="value_error",
                        ),
                    ],
                )
        else:
            if payload.category_id is None:
                raise AppError(
                    status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                    code="validation_error",
                    message="Request validation failed.",
                    details=[
                        ValidationErrorItem(
                            field="body.category_id",
                            message="Income and expense rules require a category_id.",
                            type="value_error",
                        ),
                    ],
                )
            expected_kind: CategoryKind = (
                CategoryKind.INCOME
                if tx_type is TransactionType.INCOME
                else CategoryKind.EXPENSE
            )
            _get_active_category(
                db,
                user_id=user.id,
                category_id=payload.category_id,
                expected_kind=expected_kind,
            )
            next_category_id = payload.category_id

    if "amount" in fields_set:
        if payload.amount is None:
            raise AppError(
                status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                code="validation_error",
                message="Request validation failed.",
                details=[
                    ValidationErrorItem(
                        field="body.amount",
                        message="Amount cannot be null.",
                        type="value_error",
                    ),
                ],
            )
        try:
            rule.amount = validate_money_precision(payload.amount, rule.currency)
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

    if "description" in fields_set:
        if payload.description is None:
            raise AppError(
                status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                code="validation_error",
                message="Request validation failed.",
                details=[
                    ValidationErrorItem(
                        field="body.description",
                        message="Description cannot be null.",
                        type="value_error",
                    ),
                ],
            )
        rule.description = payload.description

    if "notes" in fields_set:
        rule.notes = payload.notes
    if "frequency" in fields_set and payload.frequency is not None:
        rule.frequency = payload.frequency
    if "interval" in fields_set and payload.interval is not None:
        rule.interval = payload.interval
    if "is_active" in fields_set and payload.is_active is not None:
        rule.is_active = payload.is_active

    next_end_date: date | None = (
        payload.end_date if "end_date" in fields_set else rule.end_date
    )
    if next_end_date is not None and next_end_date < rule.start_date:
        raise AppError(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            code="validation_error",
            message="Request validation failed.",
            details=[
                ValidationErrorItem(
                    field="body.end_date",
                    message="End date must be on or after start date.",
                    type="value_error",
                ),
            ],
        )

    next_run: date | None = (
        payload.next_run_date if "next_run_date" in fields_set else rule.next_run_date
    )
    if next_run is not None and next_run < rule.start_date:
        raise AppError(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            code="validation_error",
            message="Request validation failed.",
            details=[
                ValidationErrorItem(
                    field="body.next_run_date",
                    message="Next run date must be on or after start date.",
                    type="value_error",
                ),
            ],
        )
    if next_run is not None and next_end_date is not None and next_run > next_end_date:
        if "next_run_date" in fields_set:
            raise AppError(
                status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                code="validation_error",
                message="Request validation failed.",
                details=[
                    ValidationErrorItem(
                        field="body.next_run_date",
                        message="Next run date cannot be after end date.",
                        type="value_error",
                    ),
                ],
            )
        next_run = None

    rule.account_id = next_account_id
    rule.destination_account_id = next_dest_id
    rule.category_id = next_category_id
    rule.end_date = next_end_date
    rule.next_run_date = next_run

    db.commit()
    return get_recurring_rule(db, user=user, rule_id=rule.id)


def delete_recurring_rule(
    db: Session,
    *,
    user: User,
    rule_id: uuid.UUID,
) -> None:
    _require_onboarded_currency(user)
    rule: RecurringRule = _lock_user_rule(
        db,
        user_id=user.id,
        rule_id=rule_id,
    )
    db.delete(rule)
    db.commit()


def post_next_occurrence(
    db: Session,
    *,
    user: User,
    rule_id: uuid.UUID,
) -> PostNextOccurrenceResponse:
    _require_onboarded_currency(user)
    rule: RecurringRule = _lock_user_rule(
        db,
        user_id=user.id,
        rule_id=rule_id,
    )
    if not rule.is_active:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="recurring_rule_inactive",
            message="Resume the recurring rule before posting an occurrence.",
        )

    while rule.next_run_date is not None and _occurrence_exists(
        db,
        rule_id=rule.id,
        scheduled_date=rule.next_run_date,
    ):
        rule.next_run_date = _compute_following_run_date(
            rule,
            from_date=rule.next_run_date,
        )

    if rule.next_run_date is None:
        db.commit()
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="recurring_rule_completed",
            message="This recurring rule has no remaining scheduled occurrences.",
        )

    scheduled_date: date = rule.next_run_date
    entry: JournalEntry = _stage_rule_occurrence(
        db,
        user=user,
        rule=rule,
        scheduled_date=scheduled_date,
    )
    rule.next_run_date = _compute_following_run_date(
        rule,
        from_date=scheduled_date,
    )
    db.commit()

    tx_response: TransactionResponse = load_transaction_response(
        db,
        user_id=user.id,
        entry_id=entry.id,
    )
    rule_response: RecurringRuleResponse = get_recurring_rule(
        db,
        user=user,
        rule_id=rule.id,
    )
    return PostNextOccurrenceResponse(
        rule=rule_response,
        transaction=tx_response,
    )


def skip_next_occurrence(
    db: Session,
    *,
    user: User,
    rule_id: uuid.UUID,
) -> RecurringRuleResponse:
    _require_onboarded_currency(user)
    rule: RecurringRule = _lock_user_rule(
        db,
        user_id=user.id,
        rule_id=rule_id,
    )

    while rule.next_run_date is not None and _occurrence_exists(
        db,
        rule_id=rule.id,
        scheduled_date=rule.next_run_date,
    ):
        rule.next_run_date = _compute_following_run_date(
            rule,
            from_date=rule.next_run_date,
        )

    if rule.next_run_date is None:
        db.commit()
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="recurring_rule_completed",
            message="This recurring rule has no remaining scheduled occurrences.",
        )

    scheduled_date: date = rule.next_run_date
    occurrence: RecurringOccurrence = RecurringOccurrence(
        rule_id=rule.id,
        user_id=user.id,
        scheduled_date=scheduled_date,
        status=RecurringOccurrenceStatus.SKIPPED,
        journal_entry_id=None,
    )
    db.add(occurrence)
    rule.next_run_date = _compute_following_run_date(
        rule,
        from_date=scheduled_date,
    )
    db.commit()
    return get_recurring_rule(db, user=user, rule_id=rule.id)


def process_due_recurring_rules(
    db: Session,
    *,
    user: User,
    as_of_date: date | None = None,
) -> ProcessDueResponse:
    _require_onboarded_currency(user)
    effective_date: date = as_of_date or date.today()

    stmt: Select[RecurringRule] = (
        select(RecurringRule)
        .where(
            RecurringRule.user_id == user.id,
            RecurringRule.is_active.is_(True),
            RecurringRule.next_run_date.is_not(None),
            RecurringRule.next_run_date <= effective_date,
        )
        .order_by(
            RecurringRule.next_run_date.asc(),
            RecurringRule.created_at.asc(),
        )
        .with_for_update()
    )
    due_rules: list[RecurringRule] = list(db.scalars(stmt).all())

    posted_entry_ids: list[uuid.UUID] = []
    skipped_existing_count: int = 0
    failed_rules: list[RecurringProcessFailure] = []
    has_more: bool = False

    for rule in due_rules:
        while rule.next_run_date is not None and rule.next_run_date <= effective_date:
            if len(posted_entry_ids) >= MAX_OCCURRENCES_PER_PROCESS:
                has_more = True
                break

            scheduled_date: date = rule.next_run_date
            if _occurrence_exists(
                db,
                rule_id=rule.id,
                scheduled_date=scheduled_date,
            ):
                skipped_existing_count += 1
                rule.next_run_date = _compute_following_run_date(
                    rule,
                    from_date=scheduled_date,
                )
                continue

            try:
                with db.begin_nested():
                    entry: JournalEntry = _stage_rule_occurrence(
                        db,
                        user=user,
                        rule=rule,
                        scheduled_date=scheduled_date,
                    )
                    rule.next_run_date = _compute_following_run_date(
                        rule,
                        from_date=scheduled_date,
                    )
                posted_entry_ids.append(entry.id)
            except AppError as exc:
                failed_rules.append(
                    RecurringProcessFailure(
                        rule_id=rule.id,
                        description=rule.description,
                        scheduled_date=scheduled_date,
                        code=exc.code,
                        message=exc.message,
                    ),
                )
                break

        if has_more:
            break

    db.commit()

    transactions: list[TransactionResponse] = [
        load_transaction_response(db, user_id=user.id, entry_id=eid)
        for eid in posted_entry_ids
    ]
    return ProcessDueResponse(
        as_of_date=effective_date,
        posted_count=len(transactions),
        skipped_existing_count=skipped_existing_count,
        has_more=has_more,
        transactions=transactions,
        failed_rules=failed_rules,
    )
