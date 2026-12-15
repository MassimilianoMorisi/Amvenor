from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Final

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.goal import SavingsGoal
    from app.models.ledger import JournalLine
    from app.models.recurring import RecurringRule
    from app.models.user import User


class AccountType(StrEnum):
    CASH = "cash"
    BANK = "bank"
    CREDIT_CARD = "credit_card"
    EQUITY = "equity"
    INCOME = "income"
    EXPENSE = "expense"


USER_ACCOUNT_TYPES: Final[frozenset[AccountType]] = frozenset(
    {
        AccountType.CASH,
        AccountType.BANK,
        AccountType.CREDIT_CARD,
    },
)
SYSTEM_ACCOUNT_TYPES: Final[frozenset[AccountType]] = frozenset(
    {
        AccountType.EQUITY,
        AccountType.INCOME,
        AccountType.EXPENSE,
    },
)


class Account(Base):
    __tablename__: str = "accounts"
    __table_args__: tuple[CheckConstraint | Index, ...] = (
        CheckConstraint("length(btrim(name)) > 0", name="name_non_blank"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_iso_format"),
        CheckConstraint(
            "(is_system = false AND account_type IN ('cash', 'bank', 'credit_card')) "
            "OR (is_system = true AND account_type IN "
            "('equity', 'income', 'expense'))",
            name="type_matches_system_flag",
        ),
        CheckConstraint(
            "NOT (is_system = true AND is_archived = true)",
            name="system_account_not_archived",
        ),
        Index("ix_accounts_user_id_is_system", "user_id", "is_system"),
        Index(
            "uq_accounts_user_system_type_currency",
            "user_id",
            "account_type",
            "currency",
            unique=True,
            postgresql_where=text("is_system = true"),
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
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    account_type: Mapped[str] = mapped_column(String(20), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    is_system: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    is_archived: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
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

    user: Mapped[User] = relationship(back_populates="accounts")
    journal_lines: Mapped[list[JournalLine]] = relationship(
        back_populates="account",
        passive_deletes="all",
    )
    recurring_rules: Mapped[list[RecurringRule]] = relationship(
        foreign_keys="RecurringRule.account_id",
        back_populates="account",
        passive_deletes="all",
    )
    destination_recurring_rules: Mapped[list[RecurringRule]] = relationship(
        foreign_keys="RecurringRule.destination_account_id",
        back_populates="destination_account",
        passive_deletes="all",
    )
    savings_goals: Mapped[list[SavingsGoal]] = relationship(
        back_populates="linked_account",
        passive_deletes="all",
    )
