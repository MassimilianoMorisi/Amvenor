import logging
from http import HTTPStatus
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings
from app.core.config import Environment, Settings
from app.core.errors import AppError
from app.db.session import get_db

logger: logging.Logger = logging.getLogger(__name__)
router: APIRouter = APIRouter()


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str
    environment: Environment


class ReadinessResponse(BaseModel):
    status: Literal["ok"]
    service: str
    environment: Environment
    database: Literal["ok"]


@router.get("/health", response_model=HealthResponse)
def read_health(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> HealthResponse:
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        environment=settings.app_env,
    )


@router.get("/health/ready", response_model=ReadinessResponse)
def read_readiness(
    settings: Annotated[Settings, Depends(get_app_settings)],
    db: Annotated[Session, Depends(get_db)],
) -> ReadinessResponse:
    try:
        db.execute(text("SELECT 1")).scalar_one()
    except SQLAlchemyError as exc:
        logger.exception("Database readiness check failed.")
        raise AppError(
            status_code=HTTPStatus.SERVICE_UNAVAILABLE,
            code="database_unavailable",
            message="Database connection is unavailable.",
        ) from exc

    return ReadinessResponse(
        status="ok",
        service=settings.app_name,
        environment=settings.app_env,
        database="ok",
    )
