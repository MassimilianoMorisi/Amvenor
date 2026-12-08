import uuid
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, get_current_user, require_csrf
from app.db.session import get_db
from app.models.category import Category, CategoryKind
from app.models.user import User
from app.schemas.category import (
    CategoryResponse,
    CreateCategoryRequest,
    UpdateCategoryRequest,
)
from app.services.category import (
    create_category,
    delete_category,
    get_category,
    list_categories,
    update_category,
)

router: APIRouter = APIRouter(prefix="/categories")


@router.get("", status_code=HTTPStatus.OK, response_model=list[CategoryResponse])
def read_categories(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    kind: Annotated[CategoryKind | None, Query()] = None,
    include_archived: Annotated[bool, Query()] = False,
) -> list[CategoryResponse]:
    categories: list[Category] = list_categories(
        db,
        user=current_user,
        kind=kind,
        include_archived=include_archived,
    )
    return [CategoryResponse.from_category(cat) for cat in categories]


@router.post("", status_code=HTTPStatus.CREATED, response_model=CategoryResponse)
def post_category(
    payload: CreateCategoryRequest,
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> CategoryResponse:
    category: Category = create_category(db, user=auth.user, payload=payload)
    return CategoryResponse.from_category(category)


@router.get(
    "/{category_id}",
    status_code=HTTPStatus.OK,
    response_model=CategoryResponse,
)
def read_category(
    category_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> CategoryResponse:
    category: Category = get_category(db, user=current_user, category_id=category_id)
    return CategoryResponse.from_category(category)


@router.patch(
    "/{category_id}",
    status_code=HTTPStatus.OK,
    response_model=CategoryResponse,
)
def patch_category(
    category_id: uuid.UUID,
    payload: UpdateCategoryRequest,
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> CategoryResponse:
    category: Category = update_category(
        db,
        user=auth.user,
        category_id=category_id,
        payload=payload,
    )
    return CategoryResponse.from_category(category)


@router.delete("/{category_id}", status_code=HTTPStatus.NO_CONTENT)
def remove_category(
    category_id: uuid.UUID,
    auth: Annotated[AuthContext, Depends(require_csrf)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    delete_category(db, user=auth.user, category_id=category_id)
    return Response(status_code=HTTPStatus.NO_CONTENT)
