import uuid
from collections.abc import Iterator
from http import HTTPStatus
from typing import Annotated, BinaryIO, Final
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import (
    AuthContext,
    get_attachment_storage,
    get_current_user,
    require_csrf,
)
from app.core.errors import AppError
from app.db.session import get_db
from app.models.attachment import MAX_ATTACHMENT_SIZE_BYTES, TransactionAttachment
from app.models.user import User
from app.schemas.attachment import TransactionAttachmentResponse
from app.services.attachment import (
    delete_transaction_attachment,
    list_transaction_attachments,
    open_transaction_attachment_content,
    upload_transaction_attachment,
)
from app.services.storage import AttachmentStorage

READ_CHUNK_BYTES: Final[int] = 64 * 1024

router: APIRouter = APIRouter(
    prefix="/transactions/{transaction_id}/attachments",
)


def _read_bounded_upload(upload: UploadFile, *, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total: int = 0
    while True:
        chunk: bytes = upload.file.read(READ_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise AppError(
                status_code=HTTPStatus.CONTENT_TOO_LARGE,
                code="file_too_large",
                message="Attachment exceeds the 5 MiB size limit.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _iter_stream_and_close(stream: BinaryIO) -> Iterator[bytes]:
    try:
        while True:
            chunk: bytes = stream.read(READ_CHUNK_BYTES)
            if not chunk:
                break
            yield chunk
    finally:
        stream.close()


def _build_content_disposition(filename: str, *, download: bool) -> str:
    disposition: str = "attachment" if download else "inline"
    ascii_fallback: str = (
        "".join(
            ch if 32 <= ord(ch) <= 126 and ch not in {'"', "\\", ";"} else "_"
            for ch in filename
        ).strip()
        or "receipt"
    )
    encoded_name: str = quote(filename, safe="")
    return (
        f"{disposition}; filename=\"{ascii_fallback}\"; filename*=UTF-8''{encoded_name}"
    )


@router.get(
    "",
    status_code=HTTPStatus.OK,
    response_model=list[TransactionAttachmentResponse],
)
def read_transaction_attachments(
    transaction_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[TransactionAttachmentResponse]:
    return list_transaction_attachments(
        db,
        user=current_user,
        transaction_id=transaction_id,
    )


@router.post(
    "",
    status_code=HTTPStatus.CREATED,
    response_model=TransactionAttachmentResponse,
)
def post_transaction_attachment(
    transaction_id: uuid.UUID,
    file: Annotated[UploadFile, File()],
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
    storage: Annotated[AttachmentStorage, Depends(get_attachment_storage)],
) -> TransactionAttachmentResponse:
    raw_bytes: bytes = _read_bounded_upload(
        file,
        max_bytes=MAX_ATTACHMENT_SIZE_BYTES,
    )
    return upload_transaction_attachment(
        db,
        storage=storage,
        user=auth.user,
        transaction_id=transaction_id,
        filename=file.filename,
        raw_bytes=raw_bytes,
    )


@router.get("/{attachment_id}/content", status_code=HTTPStatus.OK)
def read_transaction_attachment_content(
    transaction_id: uuid.UUID,
    attachment_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    storage: Annotated[AttachmentStorage, Depends(get_attachment_storage)],
    download: Annotated[bool, Query()] = False,
) -> StreamingResponse:
    attachment: TransactionAttachment
    stream: BinaryIO
    attachment, stream = open_transaction_attachment_content(
        db,
        storage=storage,
        user=current_user,
        transaction_id=transaction_id,
        attachment_id=attachment_id,
    )
    return StreamingResponse(
        _iter_stream_and_close(stream),
        media_type=attachment.content_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Content-Disposition": _build_content_disposition(
                attachment.original_filename,
                download=download,
            ),
            "Content-Length": str(attachment.size_bytes),
        },
    )


@router.delete("/{attachment_id}", status_code=HTTPStatus.NO_CONTENT)
def remove_transaction_attachment(
    transaction_id: uuid.UUID,
    attachment_id: uuid.UUID,
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
    storage: Annotated[AttachmentStorage, Depends(get_attachment_storage)],
) -> Response:
    delete_transaction_attachment(
        db,
        storage=storage,
        user=auth.user,
        transaction_id=transaction_id,
        attachment_id=attachment_id,
    )
    return Response(status_code=HTTPStatus.NO_CONTENT)
