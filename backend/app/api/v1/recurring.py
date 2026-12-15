import uuid
from datetime import date
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, get_current_user, require_csrf
from app.db.session import get_db
from app.models.user import User
from app.schemas.recurring import (
    CreateRecurringRuleRequest,
    PostNextOccurrenceResponse,
    ProcessDueRequest,
    ProcessDueResponse,
    RecurringRuleListResponse,
    RecurringRuleResponse,
    UpdateRecurringRuleRequest,
)
from app.services.recurring import (
    create_recurring_rule,
    delete_recurring_rule,
    get_recurring_rule,
    list_recurring_rules,
    post_next_occurrence,
    process_due_recurring_rules,
    skip_next_occurrence,
    update_recurring_rule,
)

router: APIRouter = APIRouter(prefix="/recurring")


@router.get(
    "",
    status_code=HTTPStatus.OK,
    response_model=RecurringRuleListResponse,
)
def read_recurring_rules(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    include_inactive: Annotated[bool, Query()] = False,
    as_of_date: Annotated[date | None, Query()] = None,
) -> RecurringRuleListResponse:
    return list_recurring_rules(
        db,
        user=current_user,
        include_inactive=include_inactive,
        as_of_date=as_of_date,
    )


@router.post(
    "",
    status_code=HTTPStatus.CREATED,
    response_model=RecurringRuleResponse,
)
def post_recurring_rule(
    payload: CreateRecurringRuleRequest,
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> RecurringRuleResponse:
    return create_recurring_rule(db, user=auth.user, payload=payload)


@router.post(
    "/process-due",
    status_code=HTTPStatus.OK,
    response_model=ProcessDueResponse,
)
def post_process_due_recurring(
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
    payload: ProcessDueRequest | None = None,
) -> ProcessDueResponse:
    as_of_date: date | None = payload.as_of_date if payload is not None else None
    return process_due_recurring_rules(
        db,
        user=auth.user,
        as_of_date=as_of_date,
    )


@router.get(
    "/{rule_id}",
    status_code=HTTPStatus.OK,
    response_model=RecurringRuleResponse,
)
def read_recurring_rule(
    rule_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> RecurringRuleResponse:
    return get_recurring_rule(db, user=current_user, rule_id=rule_id)


@router.patch(
    "/{rule_id}",
    status_code=HTTPStatus.OK,
    response_model=RecurringRuleResponse,
)
def patch_recurring_rule(
    rule_id: uuid.UUID,
    payload: UpdateRecurringRuleRequest,
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> RecurringRuleResponse:
    return update_recurring_rule(
        db,
        user=auth.user,
        rule_id=rule_id,
        payload=payload,
    )


@router.delete("/{rule_id}", status_code=HTTPStatus.NO_CONTENT)
def remove_recurring_rule(
    rule_id: uuid.UUID,
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    delete_recurring_rule(db, user=auth.user, rule_id=rule_id)
    return Response(status_code=HTTPStatus.NO_CONTENT)


@router.post(
    "/{rule_id}/post-next",
    status_code=HTTPStatus.CREATED,
    response_model=PostNextOccurrenceResponse,
)
def post_next_recurring_occurrence(
    rule_id: uuid.UUID,
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> PostNextOccurrenceResponse:
    return post_next_occurrence(db, user=auth.user, rule_id=rule_id)


@router.post(
    "/{rule_id}/skip-next",
    status_code=HTTPStatus.OK,
    response_model=RecurringRuleResponse,
)
def post_skip_next_recurring_occurrence(
    rule_id: uuid.UUID,
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> RecurringRuleResponse:
    return skip_next_occurrence(db, user=auth.user, rule_id=rule_id)
