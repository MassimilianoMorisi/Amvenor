from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, get_app_settings, get_current_user, require_csrf
from app.core.config import Settings
from app.core.security import clear_auth_cookies, set_auth_cookies
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import LoginRequest, RegisterRequest
from app.schemas.user import UserResponse
from app.services.auth import (
    CreatedSession,
    authenticate_user,
    register_user,
    revoke_session,
)

router: APIRouter = APIRouter(prefix="/auth")


@router.post(
    "/register",
    status_code=HTTPStatus.CREATED,
    response_model=UserResponse,
)
def register(
    payload: RegisterRequest,
    response: Response,
    settings: Annotated[Settings, Depends(get_app_settings)],
    db: Annotated[Session, Depends(get_db)],
) -> UserResponse:
    user: User
    created_session: CreatedSession
    user, created_session = register_user(
        db,
        email=payload.email,
        password=payload.password,
        display_name=payload.display_name,
        settings=settings,
    )
    set_auth_cookies(
        response,
        raw_session_token=created_session.raw_token,
        csrf_token=created_session.session.csrf_token,
        settings=settings,
    )
    return UserResponse.from_user(user)


@router.post("/login", status_code=HTTPStatus.OK, response_model=UserResponse)
def login(
    payload: LoginRequest,
    response: Response,
    settings: Annotated[Settings, Depends(get_app_settings)],
    db: Annotated[Session, Depends(get_db)],
) -> UserResponse:
    user: User
    created_session: CreatedSession
    user, created_session = authenticate_user(
        db,
        email=payload.email,
        password=payload.password,
        settings=settings,
    )
    set_auth_cookies(
        response,
        raw_session_token=created_session.raw_token,
        csrf_token=created_session.session.csrf_token,
        settings=settings,
    )
    return UserResponse.from_user(user)


@router.post("/logout", status_code=HTTPStatus.NO_CONTENT)
def logout(
    auth: Annotated[AuthContext, Depends(require_csrf)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    revoke_session(db, session=auth.session)
    response: Response = Response(status_code=HTTPStatus.NO_CONTENT)
    clear_auth_cookies(response, settings=settings)
    return response


@router.get("/me", status_code=HTTPStatus.OK, response_model=UserResponse)
def read_me(
    current_user: Annotated[User, Depends(get_current_user)],
) -> UserResponse:
    return UserResponse.from_user(current_user)
