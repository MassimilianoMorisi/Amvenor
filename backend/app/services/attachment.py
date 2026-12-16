import hashlib
import logging
import uuid
from http import HTTPStatus
from typing import BinaryIO, Final

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

from app.core.errors import AppError
from app.models.attachment import MAX_ATTACHMENT_SIZE_BYTES, TransactionAttachment
from app.models.ledger import JournalEntry
from app.models.user import User
from app.schemas.attachment import TransactionAttachmentResponse
from app.services.storage import AttachmentBlobNotFoundError, AttachmentStorage
from app.services.transaction import get_active_manual_entry

logger: logging.Logger = logging.getLogger(__name__)

MAX_ATTACHMENTS_PER_TRANSACTION: Final[int] = 5
MAX_FILENAME_LENGTH: Final[int] = 255

DEFAULT_EXTENSION_BY_MIME: Final[dict[str, str]] = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "application/pdf": ".pdf",
}

FORBIDDEN_FILENAME_CHARS: Final[frozenset[str]] = frozenset({'"', ";", "/", "\\"})


def detect_allowed_content_type(data: bytes) -> str:
    """Identify an allowed MIME type strictly from leading magic bytes."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"%PDF-"):
        return "application/pdf"

    raise AppError(
        status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
        code="unsupported_file_type",
        message="Only JPEG, PNG, WebP, and PDF files are supported.",
    )


def sanitize_attachment_filename(
    raw_filename: str | None,
    *,
    content_type: str,
) -> str:
    """Normalize an uploaded filename for safe metadata storage and download headers."""
    default_ext: str = DEFAULT_EXTENSION_BY_MIME.get(content_type, "")
    fallback: str = f"receipt{default_ext}"

    if not raw_filename:
        return fallback

    basename: str = raw_filename.replace("\\", "/").rsplit("/", maxsplit=1)[-1]
    cleaned_chars: list[str] = [
        ch
        for ch in basename
        if ord(ch) >= 32 and ord(ch) != 127 and ch not in FORBIDDEN_FILENAME_CHARS
    ]
    normalized: str = " ".join("".join(cleaned_chars).strip().split())
    normalized = normalized.lstrip(".")
    if not normalized:
        return fallback

    if len(normalized) <= MAX_FILENAME_LENGTH:
        return normalized

    dot_index: int = normalized.rfind(".")
    if 0 < dot_index < len(normalized) - 1:
        ext: str = normalized[dot_index:]
        if len(ext) <= 16:
            stem_budget: int = MAX_FILENAME_LENGTH - len(ext)
            return f"{normalized[:stem_budget].rstrip()}{ext}"
    return normalized[:MAX_FILENAME_LENGTH].rstrip() or fallback


def _require_onboarded_user(user: User) -> None:
    if user.base_currency is None:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="onboarding_required",
            message="Complete onboarding and select a base currency first.",
        )


def list_transaction_attachments(
    db: Session,
    *,
    user: User,
    transaction_id: uuid.UUID,
) -> list[TransactionAttachmentResponse]:
    _require_onboarded_user(user)
    get_active_manual_entry(db, user_id=user.id, transaction_id=transaction_id)

    stmt: Select[TransactionAttachment] = (
        select(TransactionAttachment)
        .where(
            TransactionAttachment.user_id == user.id,
            TransactionAttachment.journal_entry_id == transaction_id,
        )
        .order_by(
            TransactionAttachment.created_at.asc(),
            TransactionAttachment.id.asc(),
        )
    )
    attachments: list[TransactionAttachment] = list(db.scalars(stmt).all())
    return [TransactionAttachmentResponse.from_attachment(att) for att in attachments]


def upload_transaction_attachment(
    db: Session,
    *,
    storage: AttachmentStorage,
    user: User,
    transaction_id: uuid.UUID,
    filename: str | None,
    raw_bytes: bytes,
) -> TransactionAttachmentResponse:
    _require_onboarded_user(user)

    if not raw_bytes:
        raise AppError(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            code="empty_file",
            message="The uploaded file is empty.",
        )
    if len(raw_bytes) > MAX_ATTACHMENT_SIZE_BYTES:
        raise AppError(
            status_code=HTTPStatus.CONTENT_TOO_LARGE,
            code="file_too_large",
            message="Attachment exceeds the 5 MiB size limit.",
        )

    content_type: str = detect_allowed_content_type(raw_bytes)
    safe_filename: str = sanitize_attachment_filename(
        filename,
        content_type=content_type,
    )

    entry: JournalEntry = get_active_manual_entry(
        db,
        user_id=user.id,
        transaction_id=transaction_id,
        for_update=True,
    )

    count_stmt = select(func.count(TransactionAttachment.id)).where(
        TransactionAttachment.user_id == user.id,
        TransactionAttachment.journal_entry_id == entry.id,
    )
    existing_count: int = int(db.scalar(count_stmt) or 0)
    if existing_count >= MAX_ATTACHMENTS_PER_TRANSACTION:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="max_attachments_reached",
            message=(
                f"A transaction can have at most "
                f"{MAX_ATTACHMENTS_PER_TRANSACTION} attachments."
            ),
        )

    attachment_id: uuid.UUID = uuid.uuid4()
    storage_key: str = f"{user.id}/{attachment_id}"
    sha256_hex: str = hashlib.sha256(raw_bytes).hexdigest()

    storage.put(storage_key, raw_bytes)

    attachment: TransactionAttachment = TransactionAttachment(
        id=attachment_id,
        user_id=user.id,
        journal_entry_id=entry.id,
        original_filename=safe_filename,
        content_type=content_type,
        size_bytes=len(raw_bytes),
        sha256_hex=sha256_hex,
        storage_key=storage_key,
    )
    try:
        db.add(attachment)
        db.commit()
    except Exception:
        db.rollback()
        try:
            storage.delete(storage_key)
        except OSError:
            logger.warning(
                "Failed to roll back uploaded attachment blob %r.",
                storage_key,
            )
        raise

    db.refresh(attachment)
    return TransactionAttachmentResponse.from_attachment(attachment)


def open_transaction_attachment_content(
    db: Session,
    *,
    storage: AttachmentStorage,
    user: User,
    transaction_id: uuid.UUID,
    attachment_id: uuid.UUID,
) -> tuple[TransactionAttachment, BinaryIO]:
    _require_onboarded_user(user)
    get_active_manual_entry(db, user_id=user.id, transaction_id=transaction_id)

    stmt: Select[TransactionAttachment] = select(TransactionAttachment).where(
        TransactionAttachment.id == attachment_id,
        TransactionAttachment.journal_entry_id == transaction_id,
        TransactionAttachment.user_id == user.id,
    )
    attachment: TransactionAttachment | None = db.scalar(stmt)
    if attachment is None:
        raise AppError(
            status_code=HTTPStatus.NOT_FOUND,
            code="attachment_not_found",
            message="Attachment not found.",
        )

    try:
        stream: BinaryIO = storage.open_stream(attachment.storage_key)
    except AttachmentBlobNotFoundError as exc:
        raise AppError(
            status_code=HTTPStatus.NOT_FOUND,
            code="attachment_content_missing",
            message="Attachment file content could not be found.",
        ) from exc

    return attachment, stream


def delete_transaction_attachment(
    db: Session,
    *,
    storage: AttachmentStorage,
    user: User,
    transaction_id: uuid.UUID,
    attachment_id: uuid.UUID,
) -> None:
    _require_onboarded_user(user)
    get_active_manual_entry(
        db,
        user_id=user.id,
        transaction_id=transaction_id,
        for_update=True,
    )

    stmt: Select[TransactionAttachment] = select(TransactionAttachment).where(
        TransactionAttachment.id == attachment_id,
        TransactionAttachment.journal_entry_id == transaction_id,
        TransactionAttachment.user_id == user.id,
    )
    attachment: TransactionAttachment | None = db.scalar(stmt)
    if attachment is None:
        raise AppError(
            status_code=HTTPStatus.NOT_FOUND,
            code="attachment_not_found",
            message="Attachment not found.",
        )

    storage_key: str = attachment.storage_key
    db.delete(attachment)
    db.commit()

    try:
        storage.delete(storage_key)
    except OSError:
        logger.warning(
            "Failed to remove attachment blob %r after metadata deletion.",
            storage_key,
        )
