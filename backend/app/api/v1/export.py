import uuid
from datetime import date
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.export import FullDataExportResponse
from app.schemas.transaction import TransactionType
from app.services.export import export_full_user_data, export_transactions_csv

router: APIRouter = APIRouter(prefix="/export")


@router.get("/transactions.csv", status_code=HTTPStatus.OK)
def download_transactions_csv(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    date_from: Annotated[date | None, Query()] = None,
    date_to: Annotated[date | None, Query()] = None,
    account_id: Annotated[uuid.UUID | None, Query()] = None,
    category_id: Annotated[uuid.UUID | None, Query()] = None,
    transaction_type: Annotated[TransactionType | None, Query()] = None,
) -> Response:
    csv_content: str = export_transactions_csv(
        db,
        user=current_user,
        date_from=date_from,
        date_to=date_to,
        account_id=account_id,
        category_id=category_id,
        transaction_type=transaction_type,
    )
    return Response(
        content=csv_content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="amvenor-transactions.csv"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/data.json", status_code=HTTPStatus.OK)
def download_full_data_json(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    export_payload: FullDataExportResponse = export_full_user_data(
        db,
        user=current_user,
    )
    json_content: str = export_payload.model_dump_json(indent=2)
    return Response(
        content=json_content,
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="amvenor-export.json"',
            "Cache-Control": "no-store",
        },
    )
