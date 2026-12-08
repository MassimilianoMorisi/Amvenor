from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, require_csrf
from app.db.session import get_db
from app.models.user import User
from app.schemas.user import UpdateProfileRequest, UserResponse
from app.services.user import update_user_profile

router: APIRouter = APIRouter(prefix="/users")


@router.patch("/me", status_code=HTTPStatus.OK, response_model=UserResponse)
def patch_me(
    payload: UpdateProfileRequest,
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> UserResponse:
    updated_user: User = update_user_profile(
        db,
        user=auth.user,
        payload=payload,
    )
    return UserResponse.from_user(updated_user)
