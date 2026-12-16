from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import ClassVar, Final

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.money import parse_money_input
from app.schemas.attachment import TransactionAttachmentResponse

MAX_SPLITS_PER_TRANSACTION: Final[int] = 50


class TransactionType(StrEnum):
    INCOME = "income"
    EXPENSE = "expense"
    TRANSFER = "transfer"


class TransactionSplitInput(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    category_id: uuid.UUID
    amount: Decimal
    memo: str | None = Field(default=None, max_length=200)

    @field_validator("amount", mode="before")
    @classmethod
    def validate_amount_format(cls, value: object) -> Decimal:
        return parse_money_input(value)

    @field_validator("memo")
    @classmethod
    def normalize_memo(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped: str = value.strip()
        return stripped if stripped else None

    @model_validator(mode="after")
    def validate_positive_amount(self) -> TransactionSplitInput:
        if self.amount <= Decimal("0"):
            raise ValueError("Split amount must be strictly positive.")
        return self


class TransactionPayload(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    transaction_type: TransactionType
    transaction_date: date
    amount: Decimal
    description: str = Field(min_length=1, max_length=200)
    notes: str | None = Field(default=None, max_length=1000)
    account_id: uuid.UUID
    destination_account_id: uuid.UUID | None = None
    category_id: uuid.UUID | None = None
    splits: list[TransactionSplitInput] | None = None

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
    def validate_transaction_rules(self) -> TransactionPayload:
        if self.amount <= Decimal("0"):
            raise ValueError("Transaction amount must be strictly positive.")

        if self.transaction_type is TransactionType.TRANSFER:
            if self.destination_account_id is None:
                raise ValueError(
                    "Transfer transactions require a destination_account_id.",
                )
            if self.destination_account_id == self.account_id:
                raise ValueError(
                    "Source and destination accounts must be different.",
                )
            if self.category_id is not None:
                raise ValueError("Transfer transactions cannot have a category.")
            if self.splits is not None:
                raise ValueError("Transfer transactions cannot have splits.")
            return self

        if self.destination_account_id is not None:
            raise ValueError(
                "Only transfer transactions can specify destination_account_id.",
            )
        if self.category_id is not None and self.splits is not None:
            raise ValueError("Specify either category_id or splits, not both.")
        if self.category_id is None and self.splits is None:
            raise ValueError(
                "Income and expense transactions require a category_id or splits.",
            )
        if self.splits is not None:
            if len(self.splits) < 2:
                raise ValueError(
                    "Split transactions require at least two split items.",
                )
            if len(self.splits) > MAX_SPLITS_PER_TRANSACTION:
                raise ValueError(
                    f"Split transactions support at most "
                    f"{MAX_SPLITS_PER_TRANSACTION} split items.",
                )
            splits_total: Decimal = sum(
                (split.amount for split in self.splits),
                Decimal("0"),
            )
            if splits_total != self.amount:
                raise ValueError(
                    "Split amounts must sum exactly to the transaction amount.",
                )
        return self


class CreateTransactionRequest(TransactionPayload):
    pass


class UpdateTransactionRequest(TransactionPayload):
    pass


class TransactionSplitResponse(BaseModel):
    id: uuid.UUID
    category_id: uuid.UUID
    category_name: str
    amount: str
    memo: str | None


class TransactionResponse(BaseModel):
    id: uuid.UUID
    transaction_type: TransactionType
    transaction_date: date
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
    is_split: bool
    splits: list[TransactionSplitResponse]
    attachments: list[TransactionAttachmentResponse] = Field(default_factory=list)
    supersedes_entry_id: uuid.UUID | None
    created_at: datetime
