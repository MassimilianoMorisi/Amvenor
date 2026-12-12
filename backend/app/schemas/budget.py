from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import ClassVar

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from app.core.dates import MONTH_PATTERN
from app.core.money import parse_money_input


class BudgetStatus(StrEnum):
    ON_TRACK = "on_track"
    WARNING = "warning"
    OVER_BUDGET = "over_budget"


def _validate_iso_month(value: str) -> str:
    stripped: str = value.strip()
    if not MONTH_PATTERN.match(stripped):
        raise ValueError("Month must be in YYYY-MM format.")
    return stripped


class CreateBudgetRequest(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    category_id: uuid.UUID
    month: str
    amount: Decimal

    @field_validator("month")
    @classmethod
    def validate_month(cls, value: str) -> str:
        return _validate_iso_month(value)

    @field_validator("amount", mode="before")
    @classmethod
    def validate_amount_format(cls, value: object) -> Decimal:
        return parse_money_input(value)

    @model_validator(mode="after")
    def validate_positive_amount(self) -> CreateBudgetRequest:
        if self.amount <= Decimal("0"):
            raise ValueError("Budget amount must be strictly positive.")
        return self


class UpdateBudgetRequest(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    amount: Decimal

    @field_validator("amount", mode="before")
    @classmethod
    def validate_amount_format(cls, value: object) -> Decimal:
        return parse_money_input(value)

    @model_validator(mode="after")
    def validate_positive_amount(self) -> UpdateBudgetRequest:
        if self.amount <= Decimal("0"):
            raise ValueError("Budget amount must be strictly positive.")
        return self


class CopyPreviousBudgetsRequest(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    target_month: str

    @field_validator("target_month")
    @classmethod
    def validate_target_month(cls, value: str) -> str:
        return _validate_iso_month(value)


class BudgetItemResponse(BaseModel):
    id: uuid.UUID
    category_id: uuid.UUID
    category_name: str
    parent_category_id: uuid.UUID | None
    parent_category_name: str | None
    is_parent_category: bool
    category_is_archived: bool
    month: str
    currency: str
    limit_amount: str
    spent_amount: str
    remaining_amount: str
    percent_used: str
    status: BudgetStatus
    created_at: datetime
    updated_at: datetime


class MonthlyBudgetsResponse(BaseModel):
    month: str
    period_start: date
    period_end: date
    currency: str
    total_budgeted: str
    total_spent: str
    total_remaining: str
    percent_used: str
    over_budget_count: int
    budgets: list[BudgetItemResponse]


class CopyPreviousBudgetsResponse(BaseModel):
    source_month: str
    target_month: str
    created_count: int
    skipped_count: int
