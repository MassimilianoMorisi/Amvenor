import hashlib
import hmac
import secrets
from functools import lru_cache
from typing import Final, Literal

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Response

from app.core.config import CookieSameSite, Settings

PASSWORD_HASHER: Final[PasswordHasher] = PasswordHasher(type=Type.ID)
SESSION_TOKEN_BYTES: Final[int] = 32
CSRF_TOKEN_BYTES: Final[int] = 32


@lru_cache(maxsize=1)
def get_dummy_password_hash() -> str:
    return PASSWORD_HASHER.hash("amvenor-timing-mitigation-dummy-secret")


def hash_password(password: str) -> str:
    return PASSWORD_HASHER.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return PASSWORD_HASHER.verify(password_hash, password)
    except VerifyMismatchError, VerificationError, InvalidHashError:
        return False


def password_needs_rehash(password_hash: str) -> bool:
    return PASSWORD_HASHER.check_needs_rehash(password_hash)


def generate_session_token() -> str:
    return secrets.token_urlsafe(SESSION_TOKEN_BYTES)


def hash_session_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_csrf_token() -> str:
    return secrets.token_hex(CSRF_TOKEN_BYTES)


def verify_csrf_token(provided_token: str | None, expected_token: str) -> bool:
    if not provided_token:
        return False
    return hmac.compare_digest(provided_token, expected_token)


def _to_cookie_samesite(same_site: CookieSameSite) -> Literal["lax", "strict"]:
    if same_site is CookieSameSite.STRICT:
        return "strict"
    return "lax"


def set_auth_cookies(
    response: Response,
    *,
    raw_session_token: str,
    csrf_token: str,
    settings: Settings,
) -> None:
    same_site: Literal["lax", "strict"] = _to_cookie_samesite(
        settings.session_cookie_same_site,
    )
    max_age: int = settings.session_ttl_seconds

    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_session_token,
        max_age=max_age,
        path="/",
        secure=settings.session_cookie_secure,
        httponly=True,
        samesite=same_site,
    )
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_token,
        max_age=max_age,
        path="/",
        secure=settings.session_cookie_secure,
        httponly=False,
        samesite=same_site,
    )


def clear_auth_cookies(response: Response, *, settings: Settings) -> None:
    same_site: Literal["lax", "strict"] = _to_cookie_samesite(
        settings.session_cookie_same_site,
    )

    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        secure=settings.session_cookie_secure,
        httponly=True,
        samesite=same_site,
    )
    response.delete_cookie(
        key=settings.csrf_cookie_name,
        path="/",
        secure=settings.session_cookie_secure,
        httponly=False,
        samesite=same_site,
    )
