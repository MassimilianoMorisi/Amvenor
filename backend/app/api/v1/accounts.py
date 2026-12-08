import uuid
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, get_current_user, require_csrf
from app.db.session import get_db
from app.models.user import User
from app.schemas.account import (
    AccountResponse,
    CreateAccountRequest,
    UpdateAccountRequest,
)
from app.services.account import (
    create_account,
    delete_account,
    get_account,
    list_accounts,
    update_account,
)

router: APIRouter = APIRouter(prefix="/accounts")


@router.get("", status_code=HTTPStatus.OK, response_model=list[AccountResponse])
def read_accounts(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    include_archived: Annotated[bool, Query()] = False,
) -> list[AccountResponse]:
    items = list_accounts(db, user=current_user, include_archived=include_archived)
    return [
        AccountResponse.from_account(account, balance=balance)
        for account, balance in items
    ]


@router.post("", status_code=HTTPStatus.CREATED, response_model=AccountResponse)
def post_account(
    payload: CreateAccountRequest,
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> AccountResponse:
    account, balance = create_account(db, user=auth.user, payload=payload)
    return AccountResponse.from_account(account, balance=balance)


@router.get(
    "/{account_id}",
    status_code=HTTPStatus.OK,
    response_model=AccountResponse,
)
def read_account(
    account_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> AccountResponse:
    account, balance = get_account(db, user=current_user, account_id=account_id)
    return AccountResponse.from_account(account, balance=balance)


@router.patch(
    "/{account_id}",
    status_code=HTTPStatus.OK,
    response_model=AccountResponse,
)
def patch_account(
    account_id: uuid.UUID,
    payload: UpdateAccountRequest,
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> AccountResponse:
    account, balance = update_account(
        db,
        user=auth.user,
        account_id=account_id,
        payload=payload,
    )
    return AccountResponse.from_account(account, balance=balance)


@router.delete("/{account_id}", status_code=HTTPStatus.NO_CONTENT)
def remove_account(
    account_id: uuid.UUID,
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    delete_account(db, user=auth.user, account_id=account_id)
    return Response(status_code=HTTPStatus.NO_CONTENT)
