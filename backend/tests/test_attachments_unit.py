from pathlib import Path

import pytest

from app.core.errors import AppError
from app.services.attachment import (
    detect_allowed_content_type,
    sanitize_attachment_filename,
)
from app.services.storage import AttachmentBlobNotFoundError, LocalFilesystemStorage


def test_detect_allowed_content_type_accepts_valid_magic_bytes() -> None:
    assert detect_allowed_content_type(b"\xff\xd8\xff\xe0jpeg-data") == "image/jpeg"
    assert detect_allowed_content_type(b"\x89PNG\r\n\x1a\npng-data") == "image/png"
    assert detect_allowed_content_type(b"RIFF\x24\x00\x00\x00WEBPVP8 ") == "image/webp"
    assert detect_allowed_content_type(b"%PDF-1.7\n%body") == "application/pdf"


@pytest.mark.parametrize(
    "payload",
    [
        b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>",
        b"<!DOCTYPE html><html><body>hi</body></html>",
        b"plain text receipt",
        b"RIFF\x24\x00\x00\x00WAVEfmt ",
        b"MZ\x90\x00",
    ],
)
def test_detect_allowed_content_type_rejects_disallowed_bytes(
    payload: bytes,
) -> None:
    with pytest.raises(AppError) as exc_info:
        detect_allowed_content_type(payload)
    assert exc_info.value.code == "unsupported_file_type"


def test_sanitize_attachment_filename() -> None:
    assert (
        sanitize_attachment_filename(
            "../../etc/passwd.png",
            content_type="image/png",
        )
        == "passwd.png"
    )
    assert (
        sanitize_attachment_filename(
            'C:\\Users\\demo\\receipt "01";\r\n.pdf',
            content_type="application/pdf",
        )
        == "receipt 01.pdf"
    )
    assert (
        sanitize_attachment_filename("   ...  ", content_type="image/jpeg")
        == "receipt.jpg"
    )
    long_name: str = f"{'a' * 300}.pdf"
    sanitized_long: str = sanitize_attachment_filename(
        long_name,
        content_type="application/pdf",
    )
    assert len(sanitized_long) <= 255
    assert sanitized_long.endswith(".pdf")


def test_local_filesystem_storage_lifecycle_and_traversal_guard(
    tmp_path: Path,
) -> None:
    storage: LocalFilesystemStorage = LocalFilesystemStorage(tmp_path / "blobs")
    storage.put("user-1/att-1", b"hello-bytes")

    with storage.open_stream("user-1/att-1") as stream:
        assert stream.read() == b"hello-bytes"

    storage.delete("user-1/att-1")
    with pytest.raises(AttachmentBlobNotFoundError):
        storage.open_stream("user-1/att-1")

    storage.put("user-2/a", b"1")
    storage.put("user-2/b", b"2")
    storage.delete_prefix("user-2")
    with pytest.raises(AttachmentBlobNotFoundError):
        storage.open_stream("user-2/a")

    for bad_key in ("../escape", "/abs/path", "user/../other", "a\\b", ""):
        with pytest.raises(ValueError):
            storage.put(bad_key, b"x")
