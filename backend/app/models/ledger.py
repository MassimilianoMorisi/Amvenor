from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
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
    from app.models.attachment import TransactionAttachment
    from app.models.category import Category
    from app.models.recurring import RecurringOccurrence
    from app.models.user import User


class JournalEntryType(StrEnum):
    OPENING_BALANCE = "opening_balance"
    INCOME = "income"
    EXPENSE = "expense"
    TRANSFER = "transfer"
    REVERSAL = "reversal"


class JournalEntry(Base):
    __tablename__: str = "journal_entries"
    __table_args__: tuple[CheckConstraint | UniqueConstraint | Index, ...] = (
        CheckConstraint(
            "entry_type IN "
            "('opening_balance', 'income', 'expense', 'transfer', 'reversal')",
            name="entry_type_valid",
        ),
        CheckConstraint(
            "length(btrim(description)) > 0",
            name="description_non_blank",
        ),
        CheckConstraint(
            "(entry_type = 'reversal' AND reverses_entry_id IS NOT NULL) "
            "OR (entry_type <> 'reversal' AND reverses_entry_id IS NULL)",
            name="reversal_link_matches_type",
        ),
        CheckConstraint(
            "reverses_entry_id IS NULL OR reverses_entry_id <> id",
            name="no_self_reversal",
        ),
        CheckConstraint(
            "supersedes_entry_id IS NULL OR supersedes_entry_id <> id",
            name="no_self_supersede",
        ),
        CheckConstraint(
            "NOT (entry_type = 'reversal' AND supersedes_entry_id IS NOT NULL)",
            name="reversal_cannot_supersede",
        ),
        UniqueConstraint("reverses_entry_id"),
        Index(
            "ix_journal_entries_user_id_transaction_date",
            "user_id",
            "transaction_date",
        ),
        Index(
            "ix_journal_entries_supersedes_entry_id",
            "supersedes_entry_id",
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
    entry_type: Mapped[str] = mapped_column(String(20), nullable=False)
    transaction_date: Mapped[date] = mapped_column(Date, nullable=False)
    description: Mapped[str] = mapped_column(String(200), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    reverses_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "journal_entries.id",
            deferrable=True,
            initially="DEFERRED",
        ),
        nullable=True,
    )
    supersedes_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "journal_entries.id",
            deferrable=True,
            initially="DEFERRED",
        ),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    user: Mapped[User] = relationship(back_populates="journal_entries")
    lines: Mapped[list[JournalLine]] = relationship(
        back_populates="entry",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    reversed_entry: Mapped[JournalEntry | None] = relationship(
        foreign_keys=[reverses_entry_id],
        remote_side=[id],
    )
    superseded_entry: Mapped[JournalEntry | None] = relationship(
        foreign_keys=[supersedes_entry_id],
        remote_side=[id],
    )
    recurring_occurrences: Mapped[list[RecurringOccurrence]] = relationship(
        back_populates="journal_entry",
        passive_deletes="all",
    )
    attachments: Mapped[list[TransactionAttachment]] = relationship(
        back_populates="journal_entry",
        passive_deletes="all",
    )


class JournalLine(Base):
    __tablename__: str = "journal_lines"
    __table_args__: tuple[CheckConstraint | Index, ...] = (
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_iso_format"),
        CheckConstraint("amount <> 0", name="amount_nonzero"),
        CheckConstraint(
            "memo IS NULL OR length(btrim(memo)) > 0",
            name="memo_non_blank",
        ),
        CheckConstraint("line_order >= 0", name="line_order_non_negative"),
        Index("ix_journal_lines_account_id_currency", "account_id", "currency"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    entry_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("journal_entries.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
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
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(19, 4), nullable=False)
    memo: Mapped[str | None] = mapped_column(String(200), nullable=True)
    line_order: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    entry: Mapped[JournalEntry] = relationship(back_populates="lines")
    account: Mapped[Account] = relationship(back_populates="journal_lines")
    category: Mapped[Category | None] = relationship(back_populates="journal_lines")
