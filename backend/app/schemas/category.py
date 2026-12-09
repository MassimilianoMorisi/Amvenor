from __future__ import annotations

import uuid
from datetime import datetime
from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.category import Category, CategoryKind


class CreateCategoryRequest(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    kind: CategoryKind
    parent_id: uuid.UUID | None = None

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        stripped: str = value.strip()
        if not stripped:
            raise ValueError("Category name must not be blank.")
        return stripped


class UpdateCategoryRequest(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=100)
    parent_id: uuid.UUID | None = None
    is_archived: bool | None = None

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped: str = value.strip()
        if not stripped:
            raise ValueError("Category name must not be blank.")
        return stripped


class CategoryResponse(BaseModel):
    id: uuid.UUID
    parent_id: uuid.UUID | None
    name: str
    kind: CategoryKind
    is_default: bool
    is_archived: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_category(cls, category: Category) -> CategoryResponse:
        return cls(
            id=category.id,
            parent_id=category.parent_id,
            name=category.name,
            kind=CategoryKind(category.kind),
            is_default=category.is_default,
            is_archived=category.is_archived,
            created_at=category.created_at,
            updated_at=category.updated_at,
        )
