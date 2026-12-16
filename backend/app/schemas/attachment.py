from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel

from app.models.attachment import TransactionAttachment


class TransactionAttachmentResponse(BaseModel):
    id: uuid.UUID
    transaction_id: uuid.UUID
    original_filename: str
    content_type: str
    size_bytes: int
    sha256_hex: str
    created_at: datetime

    @classmethod
    def from_attachment(
        cls,
        attachment: TransactionAttachment,
    ) -> TransactionAttachmentResponse:
        return cls(
            id=attachment.id,
            transaction_id=attachment.journal_entry_id,
            original_filename=attachment.original_filename,
            content_type=attachment.content_type,
            size_bytes=attachment.size_bytes,
            sha256_hex=attachment.sha256_hex,
            created_at=attachment.created_at,
        )
