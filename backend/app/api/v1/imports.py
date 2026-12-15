from http import HTTPStatus
from typing import Annotated, Final

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, require_csrf
from app.core.errors import AppError, ValidationErrorItem
from app.db.session import get_db
from app.schemas.imports import (
    CsvCommitRequest,
    CsvCommitResponse,
    CsvImportOptions,
    CsvPreviewResponse,
)
from app.services.imports import (
    MAX_CSV_FILE_BYTES,
    commit_csv_import,
    preview_csv_import,
)

READ_CHUNK_BYTES: Final[int] = 64 * 1024

router: APIRouter = APIRouter(prefix="/imports")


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
                message="CSV file exceeds the 2 MiB size limit.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _parse_options_json(raw_options: str | None) -> CsvImportOptions:
    if raw_options is None or not raw_options.strip():
        return CsvImportOptions()
    try:
        return CsvImportOptions.model_validate_json(raw_options)
    except ValidationError as exc:
        details: list[ValidationErrorItem] = [
            ValidationErrorItem(
                field=".".join(str(part) for part in err.get("loc", ())),
                message=str(err.get("msg", "Invalid option value")),
                type=str(err.get("type", "value_error")),
            )
            for err in exc.errors()
        ]
        raise AppError(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            code="validation_error",
            message="Invalid CSV import options.",
            details=details,
        ) from exc


@router.post(
    "/csv/preview",
    status_code=HTTPStatus.OK,
    response_model=CsvPreviewResponse,
)
def post_csv_preview(
    file: Annotated[UploadFile, File()],
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
    options: Annotated[str | None, Form()] = None,
) -> CsvPreviewResponse:
    parsed_options: CsvImportOptions = _parse_options_json(options)
    raw_bytes: bytes = _read_bounded_upload(file, max_bytes=MAX_CSV_FILE_BYTES)
    filename: str = (file.filename or "upload.csv").strip() or "upload.csv"
    return preview_csv_import(
        db,
        user=auth.user,
        filename=filename,
        raw_bytes=raw_bytes,
        options=parsed_options,
    )


@router.post(
    "/csv/commit",
    status_code=HTTPStatus.CREATED,
    response_model=CsvCommitResponse,
)
def post_csv_commit(
    payload: CsvCommitRequest,
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> CsvCommitResponse:
    return commit_csv_import(
        db,
        user=auth.user,
        payload=payload,
    )
