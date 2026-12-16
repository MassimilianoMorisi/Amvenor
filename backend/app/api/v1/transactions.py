import uuid
from datetime import date
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import (
    AuthContext,
    get_attachment_storage,
    get_current_user,
    require_csrf,
)
from app.db.session import get_db
from app.models.user import User
from app.schemas.transaction import (
    CreateTransactionRequest,
    TransactionResponse,
    TransactionType,
    UpdateTransactionRequest,
)
from app.services.storage import AttachmentStorage
from app.services.transaction import (
    create_transaction,
    delete_transaction,
    get_transaction,
    list_transactions,
    update_transaction,
)

router: APIRouter = APIRouter(prefix="/transactions")


@router.get("", status_code=HTTPStatus.OK, response_model=list[TransactionResponse])
def read_transactions(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    date_from: Annotated[date | None, Query()] = None,
    date_to: Annotated[date | None, Query()] = None,
    account_id: Annotated[uuid.UUID | None, Query()] = None,
    category_id: Annotated[uuid.UUID | None, Query()] = None,
    transaction_type: Annotated[TransactionType | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[TransactionResponse]:
    return list_transactions(
        db,
        user=current_user,
        date_from=date_from,
        date_to=date_to,
        account_id=account_id,
        category_id=category_id,
        transaction_type=transaction_type,
        limit=limit,
        offset=offset,
    )


@router.post("", status_code=HTTPStatus.CREATED, response_model=TransactionResponse)
def post_transaction(
    payload: CreateTransactionRequest,
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> TransactionResponse:
    return create_transaction(db, user=auth.user, payload=payload)


@router.get(
    "/{transaction_id}",
    status_code=HTTPStatus.OK,
    response_model=TransactionResponse,
)
def read_transaction(
    transaction_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> TransactionResponse:
    return get_transaction(db, user=current_user, transaction_id=transaction_id)


@router.put(
    "/{transaction_id}",
    status_code=HTTPStatus.OK,
    response_model=TransactionResponse,
)
def put_transaction(
    transaction_id: uuid.UUID,
    payload: UpdateTransactionRequest,
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> TransactionResponse:
    return update_transaction(
        db,
        user=auth.user,
        transaction_id=transaction_id,
        payload=payload,
    )


@router.delete("/{transaction_id}", status_code=HTTPStatus.NO_CONTENT)
def remove_transaction(
    transaction_id: uuid.UUID,
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
    storage: Annotated[AttachmentStorage, Depends(get_attachment_storage)],
) -> Response:
    delete_transaction(
        db,
        user=auth.user,
        transaction_id=transaction_id,
        storage=storage,
    )
    return Response(status_code=HTTPStatus.NO_CONTENT)
