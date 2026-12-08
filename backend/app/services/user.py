import uuid
from http import HTTPStatus

from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.user import User
from app.schemas.user import UpdateProfileRequest


def has_financial_records(db: Session, user_id: uuid.UUID) -> bool:
    """Return True once the user owns accounts or ledger entries (Phase 7)."""
    return False


def update_user_profile(
    db: Session,
    *,
    user: User,
    payload: UpdateProfileRequest,
) -> User:
    fields_set: set[str] = payload.model_fields_set
    if not fields_set:
        return user

    if "display_name" in fields_set:
        user.display_name = payload.display_name

    if "base_currency" in fields_set:
        next_currency: str | None = payload.base_currency
        if next_currency is not None and next_currency != user.base_currency:
            if has_financial_records(db, user.id):
                raise AppError(
                    status_code=HTTPStatus.CONFLICT,
                    code="base_currency_locked",
                    message=(
                        "Base currency cannot be changed after financial records exist."
                    ),
                )
            user.base_currency = next_currency

    db.commit()
    db.refresh(user)
    return user
