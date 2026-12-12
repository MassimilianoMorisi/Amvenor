import uuid
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, get_current_user, require_csrf
from app.db.session import get_db
from app.models.user import User
from app.schemas.budget import (
    BudgetItemResponse,
    CopyPreviousBudgetsRequest,
    CopyPreviousBudgetsResponse,
    CreateBudgetRequest,
    MonthlyBudgetsResponse,
    UpdateBudgetRequest,
)
from app.services.budget import (
    copy_previous_month_budgets,
    create_budget,
    delete_budget,
    list_monthly_budgets,
    update_budget,
)

router: APIRouter = APIRouter(prefix="/budgets")


@router.get("", status_code=HTTPStatus.OK, response_model=MonthlyBudgetsResponse)
def read_monthly_budgets(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    month: Annotated[
        str | None,
        Query(pattern=r"^[1-9]\d{3}-(0[1-9]|1[0-2])$"),
    ] = None,
) -> MonthlyBudgetsResponse:
    return list_monthly_budgets(db, user=current_user, month=month)


@router.post("", status_code=HTTPStatus.CREATED, response_model=BudgetItemResponse)
def post_budget(
    payload: CreateBudgetRequest,
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> BudgetItemResponse:
    return create_budget(db, user=auth.user, payload=payload)


@router.post(
    "/copy-previous",
    status_code=HTTPStatus.OK,
    response_model=CopyPreviousBudgetsResponse,
)
def post_copy_previous_budgets(
    payload: CopyPreviousBudgetsRequest,
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> CopyPreviousBudgetsResponse:
    return copy_previous_month_budgets(
        db,
        user=auth.user,
        target_month=payload.target_month,
    )


@router.patch(
    "/{budget_id}",
    status_code=HTTPStatus.OK,
    response_model=BudgetItemResponse,
)
def patch_budget(
    budget_id: uuid.UUID,
    payload: UpdateBudgetRequest,
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> BudgetItemResponse:
    return update_budget(
        db,
        user=auth.user,
        budget_id=budget_id,
        payload=payload,
    )


@router.delete("/{budget_id}", status_code=HTTPStatus.NO_CONTENT)
def remove_budget(
    budget_id: uuid.UUID,
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    delete_budget(db, user=auth.user, budget_id=budget_id)
    return Response(status_code=HTTPStatus.NO_CONTENT)
