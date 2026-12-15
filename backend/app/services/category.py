import uuid
from http import HTTPStatus

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

from app.core.errors import AppError
from app.models.budget import Budget
from app.models.category import Category, CategoryKind
from app.models.ledger import JournalLine
from app.models.recurring import RecurringRule
from app.models.user import User
from app.schemas.category import CreateCategoryRequest, UpdateCategoryRequest


def _get_user_category(
    db: Session,
    *,
    user_id: uuid.UUID,
    category_id: uuid.UUID,
) -> Category:
    stmt: Select[Category] = select(Category).where(
        Category.id == category_id,
        Category.user_id == user_id,
    )
    category: Category | None = db.scalar(stmt)
    if category is None:
        raise AppError(
            status_code=HTTPStatus.NOT_FOUND,
            code="category_not_found",
            message="Category not found.",
        )
    return category


def _validate_parent_category(
    db: Session,
    *,
    user_id: uuid.UUID,
    parent_id: uuid.UUID,
    expected_kind: CategoryKind,
    self_id: uuid.UUID | None = None,
) -> Category:
    if self_id is not None and parent_id == self_id:
        raise AppError(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            code="invalid_category_parent",
            message="A category cannot be its own parent.",
        )

    parent: Category = _get_user_category(
        db,
        user_id=user_id,
        category_id=parent_id,
    )
    if parent.is_archived:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="category_archived",
            message="Cannot nest a category under an archived parent.",
        )
    if parent.parent_id is not None:
        raise AppError(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            code="max_category_depth_exceeded",
            message="Categories support at most two levels.",
        )
    if CategoryKind(parent.kind) is not expected_kind:
        raise AppError(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            code="category_kind_mismatch",
            message="Subcategory kind must match its parent category kind.",
        )
    return parent


def _ensure_unique_sibling_name(
    db: Session,
    *,
    user_id: uuid.UUID,
    kind: CategoryKind,
    parent_id: uuid.UUID | None,
    name: str,
    exclude_id: uuid.UUID | None = None,
) -> None:
    stmt: Select[uuid.UUID] = select(Category.id).where(
        Category.user_id == user_id,
        Category.kind == kind,
        Category.is_archived.is_(False),
        func.lower(Category.name) == name.lower(),
    )
    if parent_id is None:
        stmt = stmt.where(Category.parent_id.is_(None))
    else:
        stmt = stmt.where(Category.parent_id == parent_id)
    if exclude_id is not None:
        stmt = stmt.where(Category.id != exclude_id)

    if db.scalar(stmt.limit(1)) is not None:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="category_already_exists",
            message="A category with this name already exists at this level.",
        )


def list_categories(
    db: Session,
    *,
    user: User,
    kind: CategoryKind | None = None,
    include_archived: bool = False,
) -> list[Category]:
    stmt: Select[Category] = select(Category).where(Category.user_id == user.id)
    if kind is not None:
        stmt = stmt.where(Category.kind == kind)
    if not include_archived:
        stmt = stmt.where(Category.is_archived.is_(False))
    stmt = stmt.order_by(
        Category.kind.asc(),
        Category.parent_id.is_not(None).asc(),
        Category.name.asc(),
    )
    return list(db.scalars(stmt).all())


def get_category(
    db: Session,
    *,
    user: User,
    category_id: uuid.UUID,
) -> Category:
    return _get_user_category(db, user_id=user.id, category_id=category_id)


def create_category(
    db: Session,
    *,
    user: User,
    payload: CreateCategoryRequest,
) -> Category:
    if payload.parent_id is not None:
        _validate_parent_category(
            db,
            user_id=user.id,
            parent_id=payload.parent_id,
            expected_kind=payload.kind,
        )

    _ensure_unique_sibling_name(
        db,
        user_id=user.id,
        kind=payload.kind,
        parent_id=payload.parent_id,
        name=payload.name,
    )

    category: Category = Category(
        user_id=user.id,
        parent_id=payload.parent_id,
        name=payload.name,
        kind=payload.kind,
        is_default=False,
        is_archived=False,
    )
    db.add(category)
    db.commit()
    db.refresh(category)
    return category


def update_category(
    db: Session,
    *,
    user: User,
    category_id: uuid.UUID,
    payload: UpdateCategoryRequest,
) -> Category:
    category: Category = _get_user_category(
        db,
        user_id=user.id,
        category_id=category_id,
    )
    fields_set: set[str] = payload.model_fields_set
    if not fields_set:
        return category

    next_name: str = (
        payload.name
        if "name" in fields_set and payload.name is not None
        else category.name
    )
    next_parent_id: uuid.UUID | None = (
        payload.parent_id if "parent_id" in fields_set else category.parent_id
    )
    next_archived: bool = (
        payload.is_archived
        if "is_archived" in fields_set and payload.is_archived is not None
        else category.is_archived
    )

    if next_parent_id is not None:
        has_children_stmt: Select[uuid.UUID] = (
            select(Category.id).where(Category.parent_id == category.id).limit(1)
        )
        if db.scalar(has_children_stmt) is not None:
            raise AppError(
                status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                code="max_category_depth_exceeded",
                message=(
                    "A category with subcategories cannot be moved under a parent."
                ),
            )
        _validate_parent_category(
            db,
            user_id=user.id,
            parent_id=next_parent_id,
            expected_kind=CategoryKind(category.kind),
            self_id=category.id,
        )

    if not next_archived:
        _ensure_unique_sibling_name(
            db,
            user_id=user.id,
            kind=CategoryKind(category.kind),
            parent_id=next_parent_id,
            name=next_name,
            exclude_id=category.id,
        )

    category.name = next_name
    category.parent_id = next_parent_id
    category.is_archived = next_archived

    db.commit()
    db.refresh(category)
    return category


def delete_category(
    db: Session,
    *,
    user: User,
    category_id: uuid.UUID,
) -> None:
    category: Category = _get_user_category(
        db,
        user_id=user.id,
        category_id=category_id,
    )

    has_children_stmt: Select[uuid.UUID] = (
        select(Category.id).where(Category.parent_id == category.id).limit(1)
    )
    if db.scalar(has_children_stmt) is not None:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="category_in_use",
            message=(
                "Categories with subcategories cannot be deleted; archive them instead."
            ),
        )

    has_lines_stmt: Select[uuid.UUID] = (
        select(JournalLine.id).where(JournalLine.category_id == category.id).limit(1)
    )
    if db.scalar(has_lines_stmt) is not None:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="category_in_use",
            message=(
                "Categories referenced by transactions cannot be deleted; "
                "archive them instead."
            ),
        )

    has_budgets_stmt: Select[uuid.UUID] = (
        select(Budget.id).where(Budget.category_id == category.id).limit(1)
    )
    if db.scalar(has_budgets_stmt) is not None:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="category_in_use",
            message=(
                "Categories referenced by budgets cannot be deleted; "
                "archive them instead."
            ),
        )

    has_recurring_stmt: Select[uuid.UUID] = (
        select(RecurringRule.id)
        .where(RecurringRule.category_id == category.id)
        .limit(1)
    )
    if db.scalar(has_recurring_stmt) is not None:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="category_in_use",
            message=(
                "Categories referenced by recurring rules cannot be deleted; "
                "archive them instead."
            ),
        )

    db.delete(category)
    db.commit()
