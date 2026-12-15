from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.money import parse_money_input
from app.models.recurring import RecurrenceFrequency, RecurringOccurrenceStatus
from app.schemas.transaction import TransactionResponse, TransactionType


class CreateRecurringRuleRequest(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    transaction_type: TransactionType
    amount: Decimal
    description: str = Field(min_length=1, max_length=200)
    notes: str | None = Field(default=None, max_length=1000)
    account_id: uuid.UUID
    destination_account_id: uuid.UUID | None = None
    category_id: uuid.UUID | None = None
    frequency: RecurrenceFrequency
    interval: int = Field(default=1, ge=1, le=365)
    start_date: date
    end_date: date | None = None

    @field_validator("amount", mode="before")
    @classmethod
    def validate_amount_format(cls, value: object) -> Decimal:
        return parse_money_input(value)

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str) -> str:
        stripped: str = value.strip()
        if not stripped:
            raise ValueError("Description must not be blank.")
        return stripped

    @field_validator("notes")
    @classmethod
    def normalize_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped: str = value.strip()
        return stripped if stripped else None

    @model_validator(mode="after")
    def validate_rule(self) -> CreateRecurringRuleRequest:
        if self.amount <= Decimal("0"):
            raise ValueError("Amount must be strictly positive.")
        if self.end_date is not None and self.end_date < self.start_date:
            raise ValueError("End date must be on or after start date.")

        if self.transaction_type is TransactionType.TRANSFER:
            if self.destination_account_id is None:
                raise ValueError(
                    "Transfer rules require a destination_account_id.",
                )
            if self.destination_account_id == self.account_id:
                raise ValueError(
                    "Source and destination accounts must be different.",
                )
            if self.category_id is not None:
                raise ValueError("Transfer rules cannot have a category.")
        else:
            if self.category_id is None:
                raise ValueError(
                    "Income and expense rules require a category_id.",
                )
            if self.destination_account_id is not None:
                raise ValueError(
                    "Only transfer rules can specify destination_account_id.",
                )
        return self


class UpdateRecurringRuleRequest(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    amount: Decimal | None = None
    description: str | None = Field(default=None, min_length=1, max_length=200)
    notes: str | None = Field(default=None, max_length=1000)
    account_id: uuid.UUID | None = None
    destination_account_id: uuid.UUID | None = None
    category_id: uuid.UUID | None = None
    frequency: RecurrenceFrequency | None = None
    interval: int | None = Field(default=None, ge=1, le=365)
    end_date: date | None = None
    next_run_date: date | None = None
    is_active: bool | None = None

    @field_validator("amount", mode="before")
    @classmethod
    def validate_amount_format(cls, value: object) -> Decimal | None:
        if value is None:
            return None
        return parse_money_input(value)

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped: str = value.strip()
        if not stripped:
            raise ValueError("Description must not be blank.")
        return stripped

    @field_validator("notes")
    @classmethod
    def normalize_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped: str = value.strip()
        return stripped if stripped else None

    @model_validator(mode="after")
    def validate_optional_amount(self) -> UpdateRecurringRuleRequest:
        if self.amount is not None and self.amount <= Decimal("0"):
            raise ValueError("Amount must be strictly positive.")
        return self


class ProcessDueRequest(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    as_of_date: date | None = None


class RecurringRuleResponse(BaseModel):
    id: uuid.UUID
    transaction_type: TransactionType
    amount: str
    currency: str
    description: str
    notes: str | None
    account_id: uuid.UUID
    account_name: str
    destination_account_id: uuid.UUID | None
    destination_account_name: str | None
    category_id: uuid.UUID | None
    category_name: str | None
    frequency: RecurrenceFrequency
    interval: int
    start_date: date
    end_date: date | None
    next_run_date: date | None
    is_active: bool
    is_due: bool
    occurrences_count: int
    last_occurrence_date: date | None
    last_occurrence_status: RecurringOccurrenceStatus | None
    created_at: datetime
    updated_at: datetime


class RecurringRuleListResponse(BaseModel):
    as_of_date: date
    due_count: int
    rules: list[RecurringRuleResponse]


class PostNextOccurrenceResponse(BaseModel):
    rule: RecurringRuleResponse
    transaction: TransactionResponse


class RecurringProcessFailure(BaseModel):
    rule_id: uuid.UUID
    description: str
    scheduled_date: date
    code: str
    message: str


class ProcessDueResponse(BaseModel):
    as_of_date: date
    posted_count: int
    skipped_existing_count: int
    has_more: bool
    transactions: list[TransactionResponse]
    failed_rules: list[RecurringProcessFailure]
