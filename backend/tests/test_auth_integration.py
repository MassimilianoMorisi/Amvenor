from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from typing import Any, Final

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

from app.core.config import Settings
from app.core.security import hash_session_token
from app.main import create_app
from app.models.session import UserSession
from app.models.user import User

pytestmark: Final[pytest.MarkDecorator] = pytest.mark.integration

STRONG_PASSWORD: Final[str] = "AmvenorStrongPass123!"


def _find_cookie_header(response: Response, cookie_name: str) -> str:
    set_cookie_headers: list[str] = response.headers.get_list("set-cookie")
    prefix: str = f"{cookie_name}="
    for header in set_cookie_headers:
        if header.startswith(prefix):
            return header
    raise AssertionError(f"Missing Set-Cookie header for {cookie_name!r}")


def _extract_cookie_value(response: Response, cookie_name: str) -> str:
    header: str = _find_cookie_header(response, cookie_name)
    first_part: str = header.split(";", maxsplit=1)[0]
    return first_part.split("=", maxsplit=1)[1]


def test_register_creates_user_session_and_sets_expected_cookies(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client:
        response: Response = client.post(
            "/api/v1/auth/register",
            json={
                "email": "  Alice@Example.COM ",
                "password": STRONG_PASSWORD,
                "display_name": "  Alice  ",
            },
        )
        body: dict[str, Any] = response.json()

    assert response.status_code == HTTPStatus.CREATED
    assert body["email"] == "alice@example.com"
    assert body["display_name"] == "Alice"
    assert body["base_currency"] is None
    assert body["onboarding_completed"] is False
    assert "password" not in body
    assert "password_hash" not in body

    session_header: str = _find_cookie_header(
        response,
        integration_settings.session_cookie_name,
    )
    csrf_header: str = _find_cookie_header(
        response,
        integration_settings.csrf_cookie_name,
    )
    raw_session_token: str = _extract_cookie_value(
        response,
        integration_settings.session_cookie_name,
    )
    csrf_token: str = _extract_cookie_value(
        response,
        integration_settings.csrf_cookie_name,
    )

    assert "httponly" in session_header.lower()
    assert "samesite=lax" in session_header.lower()
    assert "httponly" not in csrf_header.lower()
    assert "samesite=lax" in csrf_header.lower()

    with Session(clean_integration_db) as db:
        user_stmt: Select[User] = select(User).where(
            User.email == "alice@example.com",
        )
        stored_user: User | None = db.scalar(user_stmt)
        assert stored_user is not None
        assert stored_user.password_hash.startswith("$argon2id$")
        assert STRONG_PASSWORD not in stored_user.password_hash

        session_stmt: Select[UserSession] = select(UserSession).where(
            UserSession.user_id == stored_user.id,
        )
        stored_session: UserSession | None = db.scalar(session_stmt)
        assert stored_session is not None
        assert stored_session.token_hash == hash_session_token(raw_session_token)
        assert stored_session.token_hash != raw_session_token
        assert stored_session.csrf_token == csrf_token
        assert stored_session.revoked_at is None


def test_register_rejects_duplicate_email_case_insensitively(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client:
        first_response: Response = client.post(
            "/api/v1/auth/register",
            json={"email": "dup@example.com", "password": STRONG_PASSWORD},
        )
        second_response: Response = client.post(
            "/api/v1/auth/register",
            json={"email": "DUP@EXAMPLE.COM", "password": STRONG_PASSWORD},
        )
        second_body: dict[str, Any] = second_response.json()

    assert first_response.status_code == HTTPStatus.CREATED
    assert second_response.status_code == HTTPStatus.CONFLICT
    assert second_body["error"]["code"] == "email_already_registered"


def test_login_validates_credentials_without_email_enumeration(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client:
        register_response: Response = client.post(
            "/api/v1/auth/register",
            json={"email": "login@example.com", "password": STRONG_PASSWORD},
        )
        assert register_response.status_code == HTTPStatus.CREATED

    with TestClient(app) as anon_client:
        wrong_password_res: Response = anon_client.post(
            "/api/v1/auth/login",
            json={"email": "login@example.com", "password": "WrongPassword123!"},
        )
        unknown_email_res: Response = anon_client.post(
            "/api/v1/auth/login",
            json={"email": "nobody@example.com", "password": STRONG_PASSWORD},
        )
        valid_login_res: Response = anon_client.post(
            "/api/v1/auth/login",
            json={"email": "LOGIN@example.com", "password": STRONG_PASSWORD},
        )
        me_res: Response = anon_client.get("/api/v1/auth/me")

    assert wrong_password_res.status_code == HTTPStatus.UNAUTHORIZED
    assert unknown_email_res.status_code == HTTPStatus.UNAUTHORIZED
    assert wrong_password_res.json() == unknown_email_res.json()
    assert wrong_password_res.json()["error"]["code"] == "invalid_credentials"

    assert valid_login_res.status_code == HTTPStatus.OK
    assert valid_login_res.json()["email"] == "login@example.com"
    assert me_res.status_code == HTTPStatus.OK
    assert me_res.json()["email"] == "login@example.com"


def test_me_requires_authentication_and_rejects_expired_session(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client:
        anon_res: Response = client.get("/api/v1/auth/me")
        assert anon_res.status_code == HTTPStatus.UNAUTHORIZED
        assert anon_res.json()["error"]["code"] == "unauthorized"

        reg_res: Response = client.post(
            "/api/v1/auth/register",
            json={"email": "expiry@example.com", "password": STRONG_PASSWORD},
        )
        assert reg_res.status_code == HTTPStatus.CREATED
        raw_token: str = _extract_cookie_value(
            reg_res,
            integration_settings.session_cookie_name,
        )

        with Session(clean_integration_db) as db:
            stmt: Select[UserSession] = select(UserSession).where(
                UserSession.token_hash == hash_session_token(raw_token),
            )
            stored_session: UserSession | None = db.scalar(stmt)
            assert stored_session is not None
            past_created: datetime = datetime.now(UTC) - timedelta(hours=4)
            past_expires: datetime = datetime.now(UTC) - timedelta(hours=1)
            stored_session.created_at = past_created
            stored_session.expires_at = past_expires
            db.commit()

        expired_res: Response = client.get("/api/v1/auth/me")

    assert expired_res.status_code == HTTPStatus.UNAUTHORIZED
    assert expired_res.json()["error"]["code"] == "unauthorized"


def test_logout_requires_csrf_revokes_session_and_blocks_replay(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client:
        reg_res: Response = client.post(
            "/api/v1/auth/register",
            json={"email": "logout@example.com", "password": STRONG_PASSWORD},
        )
        raw_session_token: str = _extract_cookie_value(
            reg_res,
            integration_settings.session_cookie_name,
        )
        csrf_token: str = _extract_cookie_value(
            reg_res,
            integration_settings.csrf_cookie_name,
        )

        no_csrf_res: Response = client.post("/api/v1/auth/logout")
        bad_csrf_res: Response = client.post(
            "/api/v1/auth/logout",
            headers={"X-CSRF-Token": "invalid-csrf-token"},
        )
        logout_res: Response = client.post(
            "/api/v1/auth/logout",
            headers={"X-CSRF-Token": csrf_token},
        )
        after_logout_res: Response = client.get("/api/v1/auth/me")

    assert no_csrf_res.status_code == HTTPStatus.FORBIDDEN
    assert no_csrf_res.json()["error"]["code"] == "csrf_invalid"
    assert bad_csrf_res.status_code == HTTPStatus.FORBIDDEN
    assert logout_res.status_code == HTTPStatus.NO_CONTENT
    assert after_logout_res.status_code == HTTPStatus.UNAUTHORIZED

    with Session(clean_integration_db) as db:
        stmt: Select[UserSession] = select(UserSession).where(
            UserSession.token_hash == hash_session_token(raw_session_token),
        )
        stored_session: UserSession | None = db.scalar(stmt)
        assert stored_session is not None
        assert stored_session.revoked_at is not None

    # Replaying the old session cookie must still fail server-side.
    with TestClient(app) as replay_client:
        replay_client.cookies.set(
            integration_settings.session_cookie_name,
            raw_session_token,
        )
        replay_res: Response = replay_client.get("/api/v1/auth/me")

    assert replay_res.status_code == HTTPStatus.UNAUTHORIZED


def test_profile_and_onboarding_base_currency_rules(
    integration_settings: Settings,
    clean_integration_db: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client:
        reg_res: Response = client.post(
            "/api/v1/auth/register",
            json={"email": "onboard@example.com", "password": STRONG_PASSWORD},
        )
        csrf_token: str = _extract_cookie_value(
            reg_res,
            integration_settings.csrf_cookie_name,
        )
        csrf_headers: dict[str, str] = {"X-CSRF-Token": csrf_token}

        missing_csrf_res: Response = client.patch(
            "/api/v1/users/me",
            json={"base_currency": "EUR"},
        )
        assert missing_csrf_res.status_code == HTTPStatus.FORBIDDEN

        invalid_currency_res: Response = client.patch(
            "/api/v1/users/me",
            headers=csrf_headers,
            json={"base_currency": "XXX"},
        )
        assert invalid_currency_res.status_code == HTTPStatus.UNPROCESSABLE_ENTITY

        null_currency_res: Response = client.patch(
            "/api/v1/users/me",
            headers=csrf_headers,
            json={"base_currency": None},
        )
        assert null_currency_res.status_code == HTTPStatus.UNPROCESSABLE_ENTITY

        onboarding_res: Response = client.patch(
            "/api/v1/users/me",
            headers=csrf_headers,
            json={"display_name": "Massimiliano", "base_currency": "eur"},
        )
        onboarding_body: dict[str, Any] = onboarding_res.json()
        assert onboarding_res.status_code == HTTPStatus.OK
        assert onboarding_body["display_name"] == "Massimiliano"
        assert onboarding_body["base_currency"] == "EUR"
        assert onboarding_body["onboarding_completed"] is True

        # Editable while no financial records exist
        currency_change_res: Response = client.patch(
            "/api/v1/users/me",
            headers=csrf_headers,
            json={"base_currency": "USD"},
        )
        assert currency_change_res.status_code == HTTPStatus.OK
        assert currency_change_res.json()["base_currency"] == "USD"

        # Locked once financial records exist (ADR-0001)
        def _simulate_existing_records(db: object, user_id: object) -> bool:
            return True

        monkeypatch.setattr(
            "app.services.user.has_financial_records",
            _simulate_existing_records,
        )

        locked_change_res: Response = client.patch(
            "/api/v1/users/me",
            headers=csrf_headers,
            json={"base_currency": "GBP"},
        )
        assert locked_change_res.status_code == HTTPStatus.CONFLICT
        assert locked_change_res.json()["error"]["code"] == "base_currency_locked"

        # Updating only display_name still succeeds when currency is locked
        name_only_res: Response = client.patch(
            "/api/v1/users/me",
            headers=csrf_headers,
            json={"display_name": "Max"},
        )
        assert name_only_res.status_code == HTTPStatus.OK
        assert name_only_res.json()["display_name"] == "Max"
        assert name_only_res.json()["base_currency"] == "USD"


def test_per_user_session_and_csrf_isolation(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    app: FastAPI = create_app(integration_settings)

    with TestClient(app) as client_a, TestClient(app) as client_b:
        reg_a: Response = client_a.post(
            "/api/v1/auth/register",
            json={"email": "usera@example.com", "password": STRONG_PASSWORD},
        )
        reg_b: Response = client_b.post(
            "/api/v1/auth/register",
            json={"email": "userb@example.com", "password": STRONG_PASSWORD},
        )
        csrf_a: str = _extract_cookie_value(
            reg_a,
            integration_settings.csrf_cookie_name,
        )
        csrf_b: str = _extract_cookie_value(
            reg_b,
            integration_settings.csrf_cookie_name,
        )

        # User A's CSRF token must not work on User B's session
        cross_csrf_res: Response = client_b.patch(
            "/api/v1/users/me",
            headers={"X-CSRF-Token": csrf_a},
            json={"display_name": "Hijacked"},
        )
        assert cross_csrf_res.status_code == HTTPStatus.FORBIDDEN

        # Each user only updates and views their own profile
        update_b: Response = client_b.patch(
            "/api/v1/users/me",
            headers={"X-CSRF-Token": csrf_b},
            json={"display_name": "User B", "base_currency": "EUR"},
        )
        assert update_b.status_code == HTTPStatus.OK

        me_a: Response = client_a.get("/api/v1/auth/me")
        me_b: Response = client_b.get("/api/v1/auth/me")

    assert me_a.status_code == HTTPStatus.OK
    assert me_a.json()["email"] == "usera@example.com"
    assert me_a.json()["display_name"] is None
    assert me_a.json()["base_currency"] is None

    assert me_b.status_code == HTTPStatus.OK
    assert me_b.json()["email"] == "userb@example.com"
    assert me_b.json()["display_name"] == "User B"
    assert me_b.json()["base_currency"] == "EUR"


def test_secure_cookie_flag_is_emitted_when_enabled(
    integration_settings: Settings,
    clean_integration_db: Engine,
) -> None:
    secure_settings: Settings = integration_settings.model_copy(
        update={"session_cookie_secure": True},
    )
    app: FastAPI = create_app(secure_settings)

    with TestClient(app) as client:
        response: Response = client.post(
            "/api/v1/auth/register",
            json={"email": "secure@example.com", "password": STRONG_PASSWORD},
        )

    assert response.status_code == HTTPStatus.CREATED
    session_header: str = _find_cookie_header(
        response,
        secure_settings.session_cookie_name,
    )
    csrf_header: str = _find_cookie_header(
        response,
        secure_settings.csrf_cookie_name,
    )
    assert "; secure" in session_header.lower()
    assert "; secure" in csrf_header.lower()
