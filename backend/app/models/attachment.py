from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Final

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.ledger import JournalEntry
    from app.models.user import User

MAX_ATTACHMENT_SIZE_BYTES: Final[int] = 5 * 1024 * 1024  # 5 MiB


class TransactionAttachment(Base):
    __tablename__: str = "transaction_attachments"
    __table_args__: tuple[CheckConstraint | Index, ...] = (
        CheckConstraint(
            "length(btrim(original_filename)) > 0",
            name="filename_non_blank",
        ),
        CheckConstraint(
            "content_type IN "
            "('image/jpeg', 'image/png', 'image/webp', 'application/pdf')",
            name="content_type_valid",
        ),
        CheckConstraint(
            f"size_bytes > 0 AND size_bytes <= {MAX_ATTACHMENT_SIZE_BYTES}",
            name="size_bytes_valid",
        ),
        CheckConstraint(
            "length(sha256_hex) = 64",
            name="sha256_hex_len",
        ),
        CheckConstraint(
            "length(btrim(storage_key)) > 0",
            name="storage_key_non_blank",
        ),
        Index(
            "ix_transaction_attachments_user_id_entry_id",
            "user_id",
            "journal_entry_id",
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
    journal_entry_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "journal_entries.id",
            deferrable=True,
            initially="DEFERRED",
        ),
        nullable=False,
        index=True,
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256_hex: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        unique=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    user: Mapped[User] = relationship(back_populates="transaction_attachments")
    journal_entry: Mapped[JournalEntry] = relationship(back_populates="attachments")
