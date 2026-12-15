import uuid
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, get_current_user, require_csrf
from app.db.session import get_db
from app.models.user import User
from app.schemas.goal import (
    CreateGoalContributionRequest,
    CreateGoalRequest,
    SavingsGoalDetailResponse,
    SavingsGoalListResponse,
    SavingsGoalResponse,
    UpdateGoalRequest,
)
from app.services.goal import (
    add_goal_contribution,
    create_goal,
    delete_goal,
    delete_goal_contribution,
    get_goal_detail,
    list_goals,
    update_goal,
)

router: APIRouter = APIRouter(prefix="/goals")


@router.get("", status_code=HTTPStatus.OK, response_model=SavingsGoalListResponse)
def read_goals(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    include_archived: Annotated[bool, Query()] = False,
) -> SavingsGoalListResponse:
    return list_goals(
        db,
        user=current_user,
        include_archived=include_archived,
    )


@router.post("", status_code=HTTPStatus.CREATED, response_model=SavingsGoalResponse)
def post_goal(
    payload: CreateGoalRequest,
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> SavingsGoalResponse:
    return create_goal(db, user=auth.user, payload=payload)


@router.get(
    "/{goal_id}",
    status_code=HTTPStatus.OK,
    response_model=SavingsGoalDetailResponse,
)
def read_goal(
    goal_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> SavingsGoalDetailResponse:
    return get_goal_detail(db, user=current_user, goal_id=goal_id)


@router.patch(
    "/{goal_id}",
    status_code=HTTPStatus.OK,
    response_model=SavingsGoalResponse,
)
def patch_goal(
    goal_id: uuid.UUID,
    payload: UpdateGoalRequest,
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> SavingsGoalResponse:
    return update_goal(
        db,
        user=auth.user,
        goal_id=goal_id,
        payload=payload,
    )


@router.delete("/{goal_id}", status_code=HTTPStatus.NO_CONTENT)
def remove_goal(
    goal_id: uuid.UUID,
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    delete_goal(db, user=auth.user, goal_id=goal_id)
    return Response(status_code=HTTPStatus.NO_CONTENT)


@router.post(
    "/{goal_id}/contributions",
    status_code=HTTPStatus.CREATED,
    response_model=SavingsGoalDetailResponse,
)
def post_goal_contribution(
    goal_id: uuid.UUID,
    payload: CreateGoalContributionRequest,
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> SavingsGoalDetailResponse:
    return add_goal_contribution(
        db,
        user=auth.user,
        goal_id=goal_id,
        payload=payload,
    )


@router.delete(
    "/{goal_id}/contributions/{contribution_id}",
    status_code=HTTPStatus.NO_CONTENT,
)
def remove_goal_contribution(
    goal_id: uuid.UUID,
    contribution_id: uuid.UUID,
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    delete_goal_contribution(
        db,
        user=auth.user,
        goal_id=goal_id,
        contribution_id=contribution_id,
    )
    return Response(status_code=HTTPStatus.NO_CONTENT)
