import logging
import uuid
from datetime import date
from decimal import Decimal
from http import HTTPStatus
from typing import Final

from sqlalchemy import delete, exists, or_, select, update
from sqlalchemy.orm import Session, joinedload, selectinload
from sqlalchemy.sql import Select

from app.core.errors import AppError, ValidationErrorItem
from app.core.money import format_money, validate_money_precision
from app.models.account import Account, AccountType
from app.models.attachment import TransactionAttachment
from app.models.category import Category, CategoryKind
from app.models.ledger import JournalEntry, JournalEntryType, JournalLine
from app.models.user import User
from app.schemas.attachment import TransactionAttachmentResponse
from app.schemas.transaction import (
    CreateTransactionRequest,
    TransactionPayload,
    TransactionResponse,
    TransactionSplitResponse,
    TransactionType,
    UpdateTransactionRequest,
)
from app.services.ledger import (
    PostingSpec,
    get_or_create_system_account,
    post_journal_entry,
    reverse_journal_entry,
)
from app.services.storage import AttachmentStorage

logger: logging.Logger = logging.getLogger(__name__)

MANUAL_ENTRY_TYPES: Final[tuple[JournalEntryType, ...]] = (
    JournalEntryType.INCOME,
    JournalEntryType.EXPENSE,
    JournalEntryType.TRANSFER,
)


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
            message="Cannot post a transaction to an archived account.",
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
            message="Cannot assign an archived category.",
        )
    if CategoryKind(category.kind) is not expected_kind:
        raise AppError(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            code="category_kind_mismatch",
            message=f"Category must be of kind {expected_kind.value!r}.",
        )
    return category


def _load_hydrated_entry(
    db: Session,
    *,
    user_id: uuid.UUID,
    entry_id: uuid.UUID,
) -> JournalEntry:
    stmt: Select[JournalEntry] = (
        select(JournalEntry)
        .options(
            joinedload(JournalEntry.lines).joinedload(JournalLine.account),
            joinedload(JournalEntry.lines).joinedload(JournalLine.category),
            selectinload(JournalEntry.attachments),
        )
        .where(
            JournalEntry.id == entry_id,
            JournalEntry.user_id == user_id,
        )
    )
    entry: JournalEntry | None = db.scalars(stmt).unique().one_or_none()
    if entry is None:
        raise AppError(
            status_code=HTTPStatus.NOT_FOUND,
            code="transaction_not_found",
            message="Transaction not found.",
        )
    return entry


def get_active_manual_entry(
    db: Session,
    *,
    user_id: uuid.UUID,
    transaction_id: uuid.UUID,
    for_update: bool = False,
) -> JournalEntry:
    reversals = JournalEntry.__table__.alias("reversals")
    stmt: Select[JournalEntry] = select(JournalEntry).where(
        JournalEntry.id == transaction_id,
        JournalEntry.user_id == user_id,
        JournalEntry.entry_type.in_(MANUAL_ENTRY_TYPES),
        ~exists(
            select(reversals.c.id).where(
                reversals.c.reverses_entry_id == JournalEntry.id,
            ),
        ),
    )
    if for_update:
        stmt = stmt.with_for_update()

    entry: JournalEntry | None = db.scalar(stmt)
    if entry is None:
        raise AppError(
            status_code=HTTPStatus.NOT_FOUND,
            code="transaction_not_found",
            message="Transaction not found.",
        )
    return entry


def _to_transaction_response(entry: JournalEntry) -> TransactionResponse:
    tx_type: TransactionType = TransactionType(entry.entry_type)
    ordered_lines: list[JournalLine] = sorted(
        entry.lines,
        key=lambda line: (line.line_order, str(line.id)),
    )
    money_lines: list[JournalLine] = [
        line for line in ordered_lines if not line.account.is_system
    ]
    system_lines: list[JournalLine] = [
        line for line in ordered_lines if line.account.is_system
    ]

    primary_account: Account
    destination_account: Account | None = None
    amount: Decimal
    currency: str
    splits: list[TransactionSplitResponse] = []
    category_id: uuid.UUID | None = None
    category_name: str | None = None

    if tx_type is TransactionType.INCOME:
        if len(money_lines) != 1 or money_lines[0].amount <= Decimal("0"):
            raise ValueError("Corrupted income journal entry.")
        if not system_lines:
            raise ValueError("Corrupted income journal entry.")
        primary_line: JournalLine = money_lines[0]
        primary_account = primary_line.account
        amount = primary_line.amount
        currency = primary_line.currency

        for sys_line in system_lines:
            if sys_line.amount >= Decimal("0") or sys_line.category is None:
                raise ValueError("Corrupted income journal line.")
            splits.append(
                TransactionSplitResponse(
                    id=sys_line.id,
                    category_id=sys_line.category.id,
                    category_name=sys_line.category.name,
                    amount=format_money(-sys_line.amount, sys_line.currency),
                    memo=sys_line.memo,
                ),
            )
    elif tx_type is TransactionType.EXPENSE:
        if len(money_lines) != 1 or money_lines[0].amount >= Decimal("0"):
            raise ValueError("Corrupted expense journal entry.")
        if not system_lines:
            raise ValueError("Corrupted expense journal entry.")
        expense_line: JournalLine = money_lines[0]
        primary_account = expense_line.account
        amount = -expense_line.amount
        currency = expense_line.currency

        for sys_line in system_lines:
            if sys_line.amount <= Decimal("0") or sys_line.category is None:
                raise ValueError("Corrupted expense journal line.")
            splits.append(
                TransactionSplitResponse(
                    id=sys_line.id,
                    category_id=sys_line.category.id,
                    category_name=sys_line.category.name,
                    amount=format_money(sys_line.amount, sys_line.currency),
                    memo=sys_line.memo,
                ),
            )
    else:
        if len(money_lines) != 2:
            raise ValueError("Corrupted transfer journal entry.")
        source_candidates: list[JournalLine] = [
            line for line in money_lines if line.amount < Decimal("0")
        ]
        dest_candidates: list[JournalLine] = [
            line for line in money_lines if line.amount > Decimal("0")
        ]
        if len(source_candidates) != 1 or len(dest_candidates) != 1:
            raise ValueError("Corrupted transfer journal entry.")
        primary_account = source_candidates[0].account
        destination_account = dest_candidates[0].account
        amount = dest_candidates[0].amount
        currency = dest_candidates[0].currency

    is_split: bool = len(splits) > 1
    if len(splits) == 1:
        category_id = splits[0].category_id
        category_name = splits[0].category_name

    ordered_attachments: list[TransactionAttachment] = sorted(
        entry.attachments,
        key=lambda att: (att.created_at, str(att.id)),
    )

    return TransactionResponse(
        id=entry.id,
        transaction_type=tx_type,
        transaction_date=entry.transaction_date,
        amount=format_money(amount, currency),
        currency=currency,
        description=entry.description,
        notes=entry.notes,
        account_id=primary_account.id,
        account_name=primary_account.name,
        destination_account_id=(
            destination_account.id if destination_account is not None else None
        ),
        destination_account_name=(
            destination_account.name if destination_account is not None else None
        ),
        category_id=category_id,
        category_name=category_name,
        is_split=is_split,
        splits=splits,
        attachments=[
            TransactionAttachmentResponse.from_attachment(att)
            for att in ordered_attachments
        ],
        supersedes_entry_id=entry.supersedes_entry_id,
        created_at=entry.created_at,
    )


def _stage_manual_transaction(
    db: Session,
    *,
    user: User,
    payload: TransactionPayload,
    supersedes_entry_id: uuid.UUID | None = None,
) -> JournalEntry:
    if user.base_currency is None:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="onboarding_required",
            message="Complete onboarding and select a base currency first.",
        )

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

    postings: list[PostingSpec] = []
    entry_type: JournalEntryType

    if payload.transaction_type in (TransactionType.INCOME, TransactionType.EXPENSE):
        is_income: bool = payload.transaction_type is TransactionType.INCOME
        expected_kind: CategoryKind = (
            CategoryKind.INCOME if is_income else CategoryKind.EXPENSE
        )
        system_account_type: AccountType = (
            AccountType.INCOME if is_income else AccountType.EXPENSE
        )
        entry_type = JournalEntryType.INCOME if is_income else JournalEntryType.EXPENSE
        system_account: Account = get_or_create_system_account(
            db,
            user_id=user.id,
            account_type=system_account_type,
            currency=currency,
        )

        money_amount: Decimal = amount if is_income else -amount
        postings.append(
            PostingSpec(
                account_id=primary_account.id,
                currency=currency,
                amount=money_amount,
                line_order=0,
            ),
        )

        if payload.splits is not None:
            validated_categories: dict[uuid.UUID, Category] = {}
            splits_total: Decimal = Decimal("0")

            for idx, split in enumerate(payload.splits):
                try:
                    split_amount: Decimal = validate_money_precision(
                        split.amount,
                        currency,
                    )
                except ValueError as exc:
                    raise AppError(
                        status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                        code="validation_error",
                        message="Request validation failed.",
                        details=[
                            ValidationErrorItem(
                                field=f"body.splits.{idx}.amount",
                                message=str(exc),
                                type="value_error",
                            ),
                        ],
                    ) from exc

                split_category: Category | None = validated_categories.get(
                    split.category_id,
                )
                if split_category is None:
                    split_category = _get_active_category(
                        db,
                        user_id=user.id,
                        category_id=split.category_id,
                        expected_kind=expected_kind,
                    )
                    validated_categories[split.category_id] = split_category

                splits_total += split_amount
                signed_split_amount: Decimal = (
                    -split_amount if is_income else split_amount
                )
                postings.append(
                    PostingSpec(
                        account_id=system_account.id,
                        currency=currency,
                        amount=signed_split_amount,
                        category_id=split_category.id,
                        memo=split.memo,
                        line_order=idx + 1,
                    ),
                )

            if splits_total != amount:
                raise AppError(
                    status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                    code="validation_error",
                    message="Request validation failed.",
                    details=[
                        ValidationErrorItem(
                            field="body.splits",
                            message=(
                                "Split amounts must sum exactly to the "
                                "transaction amount."
                            ),
                            type="value_error",
                        ),
                    ],
                )
        else:
            assert payload.category_id is not None
            category: Category = _get_active_category(
                db,
                user_id=user.id,
                category_id=payload.category_id,
                expected_kind=expected_kind,
            )
            counter_amount: Decimal = -amount if is_income else amount
            postings.append(
                PostingSpec(
                    account_id=system_account.id,
                    currency=currency,
                    amount=counter_amount,
                    category_id=category.id,
                    line_order=1,
                ),
            )
    else:
        assert payload.destination_account_id is not None
        destination_account: Account = _get_active_money_account(
            db,
            user_id=user.id,
            account_id=payload.destination_account_id,
        )
        if destination_account.currency != currency:
            raise AppError(
                status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                code="currency_mismatch",
                message="Cross-currency transfers are not supported in MVP.",
            )
        entry_type = JournalEntryType.TRANSFER
        postings = [
            PostingSpec(
                account_id=primary_account.id,
                currency=currency,
                amount=-amount,
                line_order=0,
            ),
            PostingSpec(
                account_id=destination_account.id,
                currency=currency,
                amount=amount,
                line_order=1,
            ),
        ]

    return post_journal_entry(
        db,
        user_id=user.id,
        entry_type=entry_type,
        transaction_date=payload.transaction_date,
        description=payload.description,
        notes=payload.notes,
        postings=postings,
        supersedes_entry_id=supersedes_entry_id,
    )


def list_transactions(
    db: Session,
    *,
    user: User,
    date_from: date | None = None,
    date_to: date | None = None,
    account_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    transaction_type: TransactionType | None = None,
    limit: int | None = 50,
    offset: int = 0,
) -> list[TransactionResponse]:
    reversals = JournalEntry.__table__.alias("reversals")
    id_stmt: Select[uuid.UUID] = select(JournalEntry.id).where(
        JournalEntry.user_id == user.id,
        JournalEntry.entry_type.in_(MANUAL_ENTRY_TYPES),
        ~exists(
            select(reversals.c.id).where(
                reversals.c.reverses_entry_id == JournalEntry.id,
            ),
        ),
    )

    if date_from is not None:
        id_stmt = id_stmt.where(JournalEntry.transaction_date >= date_from)
    if date_to is not None:
        id_stmt = id_stmt.where(JournalEntry.transaction_date <= date_to)
    if transaction_type is not None:
        id_stmt = id_stmt.where(JournalEntry.entry_type == transaction_type.value)
    if account_id is not None:
        id_stmt = id_stmt.where(
            exists(
                select(JournalLine.id).where(
                    JournalLine.entry_id == JournalEntry.id,
                    JournalLine.account_id == account_id,
                ),
            ),
        )
    if category_id is not None:
        matching_cat_ids_stmt: Select[uuid.UUID] = select(Category.id).where(
            Category.user_id == user.id,
            or_(Category.id == category_id, Category.parent_id == category_id),
        )
        id_stmt = id_stmt.where(
            exists(
                select(JournalLine.id).where(
                    JournalLine.entry_id == JournalEntry.id,
                    JournalLine.category_id.in_(matching_cat_ids_stmt),
                ),
            ),
        )

    id_stmt = id_stmt.order_by(
        JournalEntry.transaction_date.desc(),
        JournalEntry.created_at.desc(),
        JournalEntry.id.desc(),
    )
    if limit is not None:
        id_stmt = id_stmt.limit(limit)
    if offset > 0:
        id_stmt = id_stmt.offset(offset)

    entry_ids: list[uuid.UUID] = list(db.scalars(id_stmt).all())
    if not entry_ids:
        return []

    hydrated_stmt: Select[JournalEntry] = (
        select(JournalEntry)
        .options(
            joinedload(JournalEntry.lines).joinedload(JournalLine.account),
            joinedload(JournalEntry.lines).joinedload(JournalLine.category),
            selectinload(JournalEntry.attachments),
        )
        .where(JournalEntry.id.in_(entry_ids))
    )
    entries_by_id: dict[uuid.UUID, JournalEntry] = {
        entry.id: entry for entry in db.scalars(hydrated_stmt).unique().all()
    }
    return [_to_transaction_response(entries_by_id[eid]) for eid in entry_ids]


def get_transaction(
    db: Session,
    *,
    user: User,
    transaction_id: uuid.UUID,
) -> TransactionResponse:
    get_active_manual_entry(db, user_id=user.id, transaction_id=transaction_id)
    entry: JournalEntry = _load_hydrated_entry(
        db,
        user_id=user.id,
        entry_id=transaction_id,
    )
    return _to_transaction_response(entry)


def create_transaction(
    db: Session,
    *,
    user: User,
    payload: CreateTransactionRequest,
) -> TransactionResponse:
    entry: JournalEntry = _stage_manual_transaction(db, user=user, payload=payload)
    db.commit()
    hydrated: JournalEntry = _load_hydrated_entry(
        db,
        user_id=user.id,
        entry_id=entry.id,
    )
    return _to_transaction_response(hydrated)


def update_transaction(
    db: Session,
    *,
    user: User,
    transaction_id: uuid.UUID,
    payload: UpdateTransactionRequest,
) -> TransactionResponse:
    original: JournalEntry = get_active_manual_entry(
        db,
        user_id=user.id,
        transaction_id=transaction_id,
        for_update=True,
    )
    reverse_journal_entry(db, user_id=user.id, entry=original)
    replacement: JournalEntry = _stage_manual_transaction(
        db,
        user=user,
        payload=payload,
        supersedes_entry_id=original.id,
    )
    db.execute(
        update(TransactionAttachment)
        .where(
            TransactionAttachment.journal_entry_id == original.id,
            TransactionAttachment.user_id == user.id,
        )
        .values(journal_entry_id=replacement.id),
    )
    db.commit()
    hydrated: JournalEntry = _load_hydrated_entry(
        db,
        user_id=user.id,
        entry_id=replacement.id,
    )
    return _to_transaction_response(hydrated)


def delete_transaction(
    db: Session,
    *,
    user: User,
    transaction_id: uuid.UUID,
    storage: AttachmentStorage | None = None,
) -> None:
    original: JournalEntry = get_active_manual_entry(
        db,
        user_id=user.id,
        transaction_id=transaction_id,
        for_update=True,
    )
    attachment_keys_stmt: Select[str] = select(
        TransactionAttachment.storage_key,
    ).where(
        TransactionAttachment.journal_entry_id == original.id,
        TransactionAttachment.user_id == user.id,
    )
    storage_keys: list[str] = list(db.scalars(attachment_keys_stmt).all())

    reverse_journal_entry(db, user_id=user.id, entry=original)
    if storage_keys:
        db.execute(
            delete(TransactionAttachment).where(
                TransactionAttachment.journal_entry_id == original.id,
                TransactionAttachment.user_id == user.id,
            ),
        )
    db.commit()

    if storage is not None:
        for key in storage_keys:
            try:
                storage.delete(key)
            except OSError:
                logger.warning(
                    "Failed to delete attachment blob %r after transaction deletion.",
                    key,
                )


def stage_manual_transaction(
    db: Session,
    *,
    user: User,
    payload: TransactionPayload,
    supersedes_entry_id: uuid.UUID | None = None,
) -> JournalEntry:
    """Validate and stage a manual transaction inside the caller's DB transaction."""
    return _stage_manual_transaction(
        db,
        user=user,
        payload=payload,
        supersedes_entry_id=supersedes_entry_id,
    )


def load_transaction_response(
    db: Session,
    *,
    user_id: uuid.UUID,
    entry_id: uuid.UUID,
) -> TransactionResponse:
    """Hydrate a journal entry and serialize it as TransactionResponse."""
    hydrated: JournalEntry = _load_hydrated_entry(
        db,
        user_id=user_id,
        entry_id=entry_id,
    )
    return _to_transaction_response(hydrated)
