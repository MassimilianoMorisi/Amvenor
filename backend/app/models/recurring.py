from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.account import Account
    from app.models.category import Category
    from app.models.ledger import JournalEntry
    from app.models.user import User


class RecurrenceFrequency(StrEnum):
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    YEARLY = "yearly"


class RecurringOccurrenceStatus(StrEnum):
    POSTED = "posted"
    SKIPPED = "skipped"


class RecurringRule(Base):
    __tablename__: str = "recurring_rules"
    __table_args__: tuple[CheckConstraint | Index, ...] = (
        CheckConstraint(
            "transaction_type IN ('income', 'expense', 'transfer')",
            name="transaction_type_valid",
        ),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_iso_format"),
        CheckConstraint(
            "length(btrim(description)) > 0",
            name="description_non_blank",
        ),
        CheckConstraint(
            "(transaction_type = 'transfer' "
            "AND destination_account_id IS NOT NULL "
            "AND destination_account_id <> account_id "
            "AND category_id IS NULL) "
            "OR (transaction_type IN ('income', 'expense') "
            "AND category_id IS NOT NULL "
            "AND destination_account_id IS NULL)",
            name="fields_match_transaction_type",
        ),
        CheckConstraint(
            "frequency IN ('daily', 'weekly', 'monthly', 'yearly')",
            name="frequency_valid",
        ),
        CheckConstraint(
            "interval >= 1 AND interval <= 365",
            name="interval_valid",
        ),
        CheckConstraint(
            "end_date IS NULL OR end_date >= start_date",
            name="end_date_after_start",
        ),
        CheckConstraint(
            "next_run_date IS NULL OR next_run_date >= start_date",
            name="next_run_after_start",
        ),
        Index(
            "ix_recurring_rules_user_id_is_active_next_run",
            "user_id",
            "is_active",
            "next_run_date",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    transaction_type: Mapped[str] = mapped_column(String(20), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    description: Mapped[str] = mapped_column(String(200), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    account_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "accounts.id",
            deferrable=True,
            initially="DEFERRED",
        ),
        nullable=False,
        index=True,
    )
    destination_account_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "accounts.id",
            deferrable=True,
            initially="DEFERRED",
        ),
        nullable=True,
        index=True,
    )
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "categories.id",
            deferrable=True,
            initially="DEFERRED",
        ),
        nullable=True,
        index=True,
    )
    frequency: Mapped[str] = mapped_column(String(20), nullable=False)
    interval: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    next_run_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    user: Mapped[User] = relationship(back_populates="recurring_rules")
    account: Mapped[Account] = relationship(
        foreign_keys=[account_id],
        back_populates="recurring_rules",
    )
    destination_account: Mapped[Account | None] = relationship(
        foreign_keys=[destination_account_id],
        back_populates="destination_recurring_rules",
    )
    category: Mapped[Category | None] = relationship(
        back_populates="recurring_rules",
    )
    occurrences: Mapped[list[RecurringOccurrence]] = relationship(
        back_populates="rule",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class RecurringOccurrence(Base):
    __tablename__: str = "recurring_occurrences"
    __table_args__: tuple[CheckConstraint | UniqueConstraint, ...] = (
        CheckConstraint(
            "status IN ('posted', 'skipped')",
            name="status_valid",
        ),
        CheckConstraint(
            "(status = 'posted' AND journal_entry_id IS NOT NULL) "
            "OR (status = 'skipped' AND journal_entry_id IS NULL)",
            name="entry_link_matches_status",
        ),
        UniqueConstraint(
            "rule_id",
            "scheduled_date",
            name="uq_recurring_occurrences_rule_scheduled_date",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    rule_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("recurring_rules.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    scheduled_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    journal_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "journal_entries.id",
            deferrable=True,
            initially="DEFERRED",
        ),
        nullable=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    rule: Mapped[RecurringRule] = relationship(back_populates="occurrences")
    user: Mapped[User] = relationship(back_populates="recurring_occurrences")
    journal_entry: Mapped[JournalEntry | None] = relationship(
        back_populates="recurring_occurrences",
    )
