from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from typing import Final

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.sql import Select

from app.core.config import Settings
from app.core.errors import AppError
from app.core.security import (
    generate_csrf_token,
    generate_session_token,
    get_dummy_password_hash,
    hash_password,
    hash_session_token,
    password_needs_rehash,
    verify_password,
)
from app.models.session import UserSession
from app.models.user import User
from app.services.default_categories import seed_default_categories

LAST_SEEN_UPDATE_INTERVAL: Final[timedelta] = timedelta(minutes=5)


@dataclass(frozen=True)
class CreatedSession:
    session: UserSession
    raw_token: str


def _create_user_session(
    db: Session,
    *,
    user: User,
    settings: Settings,
) -> CreatedSession:
    now: datetime = datetime.now(UTC)
    raw_token: str = generate_session_token()
    session: UserSession = UserSession(
        user_id=user.id,
        token_hash=hash_session_token(raw_token),
        csrf_token=generate_csrf_token(),
        created_at=now,
        last_seen_at=now,
        expires_at=now + timedelta(seconds=settings.session_ttl_seconds),
    )
    db.add(session)
    return CreatedSession(session=session, raw_token=raw_token)


def register_user(
    db: Session,
    *,
    email: str,
    password: str,
    display_name: str | None,
    settings: Settings,
) -> tuple[User, CreatedSession]:
    existing_stmt: Select[User] = select(User).where(User.email == email)
    existing_user: User | None = db.scalar(existing_stmt)
    if existing_user is not None:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="email_already_registered",
            message="An account with this email already exists.",
        )

    user: User = User(
        email=email,
        password_hash=hash_password(password),
        display_name=display_name,
    )
    db.add(user)

    try:
        db.flush()
        seed_default_categories(db, user_id=user.id)
        created_session: CreatedSession = _create_user_session(
            db,
            user=user,
            settings=settings,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="email_already_registered",
            message="An account with this email already exists.",
        ) from exc

    db.refresh(user)
    db.refresh(created_session.session)
    return user, created_session


def authenticate_user(
    db: Session,
    *,
    email: str,
    password: str,
    settings: Settings,
) -> tuple[User, CreatedSession]:
    user_stmt: Select[User] = select(User).where(User.email == email)
    user: User | None = db.scalar(user_stmt)

    if user is None or not user.is_active:
        verify_password(password, get_dummy_password_hash())
        raise AppError(
            status_code=HTTPStatus.UNAUTHORIZED,
            code="invalid_credentials",
            message="Invalid email or password.",
        )

    if not verify_password(password, user.password_hash):
        raise AppError(
            status_code=HTTPStatus.UNAUTHORIZED,
            code="invalid_credentials",
            message="Invalid email or password.",
        )

    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)

    created_session: CreatedSession = _create_user_session(
        db,
        user=user,
        settings=settings,
    )
    db.commit()
    db.refresh(user)
    db.refresh(created_session.session)
    return user, created_session


def resolve_active_session(
    db: Session,
    *,
    raw_token: str,
) -> tuple[User, UserSession] | None:
    token_hash: str = hash_session_token(raw_token)
    stmt: Select[UserSession] = (
        select(UserSession)
        .options(joinedload(UserSession.user))
        .where(UserSession.token_hash == token_hash)
    )
    session: UserSession | None = db.scalar(stmt)
    if session is None:
        return None

    now: datetime = datetime.now(UTC)
    if (
        session.revoked_at is not None
        or session.expires_at <= now
        or not session.user.is_active
    ):
        return None

    if now - session.last_seen_at >= LAST_SEEN_UPDATE_INTERVAL:
        session.last_seen_at = now
        db.commit()

    return session.user, session


def revoke_session(db: Session, *, session: UserSession) -> None:
    session.revoked_at = datetime.now(UTC)
    db.commit()
