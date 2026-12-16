import hashlib
import json
from http import HTTPStatus
from pathlib import Path
from typing import Any, Final

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.main import create_app
from app.models.attachment import TransactionAttachment
from app.models.user import User

pytestmark: Final[pytest.MarkDecorator] = pytest.mark.integration

STRONG_PASSWORD: Final[str] = "AmvenorStrongPass123!"
PNG_BYTES: Final[bytes] = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDRfake-png-payload"
PDF_BYTES: Final[bytes] = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF\n"
JPEG_BYTES: Final[bytes] = b"\xff\xd8\xff\xe0\x00\x10JFIFfake-jpeg-payload"


def _extract_csrf_cookie(response: Response, cookie_name: str) -> str:
    prefix: str = f"{cookie_name}="
    for header in response.headers.get_list("set-cookie"):
        if header.startswith(prefix):
            return header.split(";", maxsplit=1)[0].split("=", maxsplit=1)[1]
    raise AssertionError(f"Missing Set-Cookie header for {cookie_name!r}")


def _setup_user_with_tx(
    client: TestClient,
    *,
    settings: Settings,
    email: str,
) -> tuple[dict[str, str], str, str, str]:
    reg_res: Response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": STRONG_PASSWORD},
    )
    assert reg_res.status_code == HTTPStatus.CREATED
    headers: dict[str, str] = {
        "X-CSRF-Token": _extract_csrf_cookie(reg_res, settings.csrf_cookie_name),
    }
    assert (
        client.patch(
            "/api/v1/users/me",
            headers=headers,
            json={"base_currency": "EUR"},
        ).status_code
        == HTTPStatus.OK
    )

    bank_id: str = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={"name": "Checking", "account_type": "bank"},
    ).json()["id"]
    categories: list[dict[str, Any]] = client.get("/api/v1/categories").json()
    groceries_id: str = next(c["id"] for c in categories if c["name"] == "Groceries")
    tx_id: str = client.post(
        "/api/v1/transactions",
        headers=headers,
        json={
            "transaction_type": "expense",
            "transaction_date": "2026-12-15",
            "amount": "55.00",
            "description": "Supermarket receipt",
            "account_id": bank_id,
            "category_id": groceries_id,
        },
    ).json()["id"]
    return headers, bank_id, groceries_id, tx_id


def test_attachment_upload_stream_validation_limits_and_isolation(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client_a, TestClient(app) as client_b:
        headers_a, _, _, tx_a_id = _setup_user_with_tx(
            client_a,
            settings=integration_settings,
            email="att-a@example.com",
        )
        headers_b, _, _, _ = _setup_user_with_tx(
            client_b,
            settings=integration_settings,
            email="att-b@example.com",
        )

        assert (
            client_a.post(
                f"/api/v1/transactions/{tx_a_id}/attachments",
                files={"file": ("receipt.png", PNG_BYTES, "image/png")},
            ).status_code
            == HTTPStatus.FORBIDDEN
        )

        svg_bytes: bytes = b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"
        bad_type: Response = client_a.post(
            f"/api/v1/transactions/{tx_a_id}/attachments",
            headers=headers_a,
            files={"file": ("evil.png", svg_bytes, "image/png")},
        )
        assert bad_type.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
        assert bad_type.json()["error"]["code"] == "unsupported_file_type"

        oversized: bytes = PNG_BYTES + (b"0" * (5 * 1024 * 1024))
        too_large: Response = client_a.post(
            f"/api/v1/transactions/{tx_a_id}/attachments",
            headers=headers_a,
            files={"file": ("huge.png", oversized, "image/png")},
        )
        assert too_large.status_code == HTTPStatus.CONTENT_TOO_LARGE
        assert too_large.json()["error"]["code"] == "file_too_large"

        upload_res: Response = client_a.post(
            f"/api/v1/transactions/{tx_a_id}/attachments",
            headers=headers_a,
            files={
                "file": (
                    "../receipt.pdf",
                    PDF_BYTES,
                    "application/octet-stream",
                ),
            },
        )
        assert upload_res.status_code == HTTPStatus.CREATED
        att: dict[str, Any] = upload_res.json()
        assert att["transaction_id"] == tx_a_id
        assert att["original_filename"] == "receipt.pdf"
        assert att["content_type"] == "application/pdf"
        assert att["size_bytes"] == len(PDF_BYTES)
        assert att["sha256_hex"] == hashlib.sha256(PDF_BYTES).hexdigest()
        att_id: str = att["id"]

        tx_detail: dict[str, Any] = client_a.get(
            f"/api/v1/transactions/{tx_a_id}",
        ).json()
        assert len(tx_detail["attachments"]) == 1
        assert tx_detail["attachments"][0]["id"] == att_id

        inline_res: Response = client_a.get(
            f"/api/v1/transactions/{tx_a_id}/attachments/{att_id}/content",
        )
        assert inline_res.status_code == HTTPStatus.OK
        assert inline_res.content == PDF_BYTES
        assert inline_res.headers["content-type"] == "application/pdf"
        assert inline_res.headers["x-content-type-options"] == "nosniff"
        assert "no-store" in inline_res.headers["cache-control"]
        assert "sandbox" in inline_res.headers["content-security-policy"]
        assert inline_res.headers["content-disposition"].startswith("inline;")

        dl_res: Response = client_a.get(
            f"/api/v1/transactions/{tx_a_id}/attachments/{att_id}/content"
            "?download=true",
        )
        assert dl_res.status_code == HTTPStatus.OK
        assert dl_res.headers["content-disposition"].startswith("attachment;")

        assert (
            client_b.get(
                f"/api/v1/transactions/{tx_a_id}/attachments",
            ).status_code
            == HTTPStatus.NOT_FOUND
        )
        assert (
            client_b.get(
                f"/api/v1/transactions/{tx_a_id}/attachments/{att_id}/content",
            ).status_code
            == HTTPStatus.NOT_FOUND
        )
        assert (
            client_b.post(
                f"/api/v1/transactions/{tx_a_id}/attachments",
                headers=headers_b,
                files={"file": ("x.jpg", JPEG_BYTES, "image/jpeg")},
            ).status_code
            == HTTPStatus.NOT_FOUND
        )
        assert (
            client_b.delete(
                f"/api/v1/transactions/{tx_a_id}/attachments/{att_id}",
                headers=headers_b,
            ).status_code
            == HTTPStatus.NOT_FOUND
        )

        for idx in range(4):
            res: Response = client_a.post(
                f"/api/v1/transactions/{tx_a_id}/attachments",
                headers=headers_a,
                files={"file": (f"extra-{idx}.jpg", JPEG_BYTES, "image/jpeg")},
            )
            assert res.status_code == HTTPStatus.CREATED

        sixth_res: Response = client_a.post(
            f"/api/v1/transactions/{tx_a_id}/attachments",
            headers=headers_a,
            files={"file": ("sixth.jpg", JPEG_BYTES, "image/jpeg")},
        )
        assert sixth_res.status_code == HTTPStatus.CONFLICT
        assert sixth_res.json()["error"]["code"] == "max_attachments_reached"

        del_res: Response = client_a.delete(
            f"/api/v1/transactions/{tx_a_id}/attachments/{att_id}",
            headers=headers_a,
        )
        assert del_res.status_code == HTTPStatus.NO_CONTENT
        assert (
            len(client_a.get(f"/api/v1/transactions/{tx_a_id}/attachments").json()) == 4
        )


def test_attachment_lifecycle_on_tx_edit_delete_export_and_gdpr_cascade(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)
    storage_dir: Path = integration_settings.attachments_storage_dir

    with TestClient(app) as client:
        headers, bank_id, groceries_id, tx_id = _setup_user_with_tx(
            client,
            settings=integration_settings,
            email="att-lifecycle@example.com",
        )

        upload_res: Response = client.post(
            f"/api/v1/transactions/{tx_id}/attachments",
            headers=headers,
            files={"file": ("grocery.png", PNG_BYTES, "image/png")},
        )
        assert upload_res.status_code == HTTPStatus.CREATED
        att_id: str = upload_res.json()["id"]

        edit_res: Response = client.put(
            f"/api/v1/transactions/{tx_id}",
            headers=headers,
            json={
                "transaction_type": "expense",
                "transaction_date": "2026-12-15",
                "amount": "60.00",
                "description": "Supermarket updated",
                "account_id": bank_id,
                "category_id": groceries_id,
            },
        )
        assert edit_res.status_code == HTTPStatus.OK
        new_tx: dict[str, Any] = edit_res.json()
        new_tx_id: str = new_tx["id"]
        assert new_tx_id != tx_id
        assert len(new_tx["attachments"]) == 1
        assert new_tx["attachments"][0]["id"] == att_id
        assert new_tx["attachments"][0]["transaction_id"] == new_tx_id

        stream_res: Response = client.get(
            f"/api/v1/transactions/{new_tx_id}/attachments/{att_id}/content",
        )
        assert stream_res.status_code == HTTPStatus.OK
        assert stream_res.content == PNG_BYTES

        exported: dict[str, Any] = json.loads(
            client.get("/api/v1/export/data.json").text,
        )
        assert exported["schema_version"] == "1.5"
        assert len(exported["attachments"]) == 1
        assert exported["attachments"][0]["id"] == att_id
        assert exported["attachments"][0]["journal_entry_id"] == new_tx_id

        del_tx: Response = client.delete(
            f"/api/v1/transactions/{new_tx_id}",
            headers=headers,
        )
        assert del_tx.status_code == HTTPStatus.NO_CONTENT
        remaining_files: list[Path] = [p for p in storage_dir.rglob("*") if p.is_file()]
        assert remaining_files == []

        tx2_id: str = client.post(
            "/api/v1/transactions",
            headers=headers,
            json={
                "transaction_type": "expense",
                "transaction_date": "2026-12-16",
                "amount": "12.00",
                "description": "Coffee",
                "account_id": bank_id,
                "category_id": groceries_id,
            },
        ).json()["id"]
        assert (
            client.post(
                f"/api/v1/transactions/{tx2_id}/attachments",
                headers=headers,
                files={"file": ("coffee.jpg", JPEG_BYTES, "image/jpeg")},
            ).status_code
            == HTTPStatus.CREATED
        )

    with Session(clean_integration_db) as db:
        user: User | None = db.scalar(
            select(User).where(User.email == "att-lifecycle@example.com"),
        )
        assert user is not None
        db.delete(user)
        db.commit()
        assert db.scalar(select(func.count(TransactionAttachment.id))) == 0
