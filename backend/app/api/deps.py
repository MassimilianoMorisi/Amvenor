from dataclasses import dataclass
from http import HTTPStatus
from typing import Annotated, Final

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.core.security import verify_csrf_token
from app.db.session import get_db
from app.models.session import UserSession
from app.models.user import User
from app.services.auth import resolve_active_session
from app.services.storage import AttachmentStorage

CSRF_HEADER_NAME: Final[str] = "X-CSRF-Token"


@dataclass(frozen=True)
class AuthContext:
    user: User
    session: UserSession


def get_app_settings(request: Request) -> Settings:
    settings: object = request.app.state.settings
    if not isinstance(settings, Settings):
        raise RuntimeError("Application settings are not initialized.")
    return settings


def get_attachment_storage(request: Request) -> AttachmentStorage:
    storage: object = request.app.state.attachment_storage
    if not isinstance(storage, AttachmentStorage):
        raise RuntimeError("Attachment storage is not initialized.")
    return storage


def get_current_auth(
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
    db: Annotated[Session, Depends(get_db)],
) -> AuthContext:
    raw_token: str | None = request.cookies.get(settings.session_cookie_name)
    if not raw_token:
        raise AppError(
            status_code=HTTPStatus.UNAUTHORIZED,
            code="unauthorized",
            message="Authentication required.",
        )

    resolved: tuple[User, UserSession] | None = resolve_active_session(
        db,
        raw_token=raw_token,
    )
    if resolved is None:
        raise AppError(
            status_code=HTTPStatus.UNAUTHORIZED,
            code="unauthorized",
            message="Authentication required.",
        )

    user: User = resolved[0]
    session: UserSession = resolved[1]
    return AuthContext(user=user, session=session)


def get_current_user(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
) -> User:
    return auth.user


def require_csrf(
    request: Request,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
) -> AuthContext:
    provided_csrf: str | None = request.headers.get(CSRF_HEADER_NAME)
    if not verify_csrf_token(provided_csrf, auth.session.csrf_token):
        raise AppError(
            status_code=HTTPStatus.FORBIDDEN,
            code="csrf_invalid",
            message="Invalid or missing CSRF token.",
        )
    return auth
