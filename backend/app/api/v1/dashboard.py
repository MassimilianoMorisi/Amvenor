from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.dashboard import DashboardSummaryResponse
from app.services.dashboard import get_dashboard_summary

router: APIRouter = APIRouter(prefix="/dashboard")


@router.get(
    "/summary",
    status_code=HTTPStatus.OK,
    response_model=DashboardSummaryResponse,
)
def read_dashboard_summary(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    month: Annotated[
        str | None,
        Query(pattern=r"^[1-9]\d{3}-(0[1-9]|1[0-2])$"),
    ] = None,
) -> DashboardSummaryResponse:
    return get_dashboard_summary(db, user=current_user, month=month)
