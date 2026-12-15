from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.money import parse_money_input


class GoalStatus(StrEnum):
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"


class CreateGoalRequest(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    target_amount: Decimal
    target_date: date | None = None
    linked_account_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        stripped: str = value.strip()
        if not stripped:
            raise ValueError("Goal name must not be blank.")
        return stripped

    @field_validator("target_amount", mode="before")
    @classmethod
    def validate_target_amount_format(cls, value: object) -> Decimal:
        return parse_money_input(value)

    @field_validator("notes")
    @classmethod
    def normalize_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped: str = value.strip()
        return stripped if stripped else None

    @model_validator(mode="after")
    def validate_positive_target(self) -> CreateGoalRequest:
        if self.target_amount <= Decimal("0"):
            raise ValueError("Target amount must be strictly positive.")
        return self


class UpdateGoalRequest(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=100)
    target_amount: Decimal | None = None
    target_date: date | None = None
    linked_account_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=1000)
    is_archived: bool | None = None

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped: str = value.strip()
        if not stripped:
            raise ValueError("Goal name must not be blank.")
        return stripped

    @field_validator("target_amount", mode="before")
    @classmethod
    def validate_target_amount_format(cls, value: object) -> Decimal | None:
        if value is None:
            return None
        return parse_money_input(value)

    @field_validator("notes")
    @classmethod
    def normalize_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped: str = value.strip()
        return stripped if stripped else None

    @model_validator(mode="after")
    def validate_optional_target(self) -> UpdateGoalRequest:
        if self.target_amount is not None and self.target_amount <= Decimal("0"):
            raise ValueError("Target amount must be strictly positive.")
        return self


class CreateGoalContributionRequest(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    amount: Decimal
    contribution_date: date | None = None
    note: str | None = Field(default=None, max_length=200)

    @field_validator("amount", mode="before")
    @classmethod
    def validate_amount_format(cls, value: object) -> Decimal:
        return parse_money_input(value)

    @field_validator("note")
    @classmethod
    def normalize_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped: str = value.strip()
        return stripped if stripped else None

    @model_validator(mode="after")
    def validate_nonzero_amount(self) -> CreateGoalContributionRequest:
        if self.amount == Decimal("0"):
            raise ValueError("Contribution amount must be non-zero.")
        return self


class GoalContributionResponse(BaseModel):
    id: uuid.UUID
    goal_id: uuid.UUID
    contribution_date: date
    amount: str
    currency: str
    note: str | None
    created_at: datetime


class SavingsGoalResponse(BaseModel):
    id: uuid.UUID
    name: str
    target_amount: str
    current_amount: str
    remaining_amount: str
    percent_complete: str
    status: GoalStatus
    currency: str
    target_date: date | None
    linked_account_id: uuid.UUID | None
    linked_account_name: str | None
    notes: str | None
    is_archived: bool
    contributions_count: int
    created_at: datetime
    updated_at: datetime


class SavingsGoalDetailResponse(SavingsGoalResponse):
    contributions: list[GoalContributionResponse]


class SavingsGoalListResponse(BaseModel):
    currency: str
    total_target: str
    total_saved: str
    total_remaining: str
    percent_complete: str
    active_count: int
    completed_count: int
    goals: list[SavingsGoalResponse]
