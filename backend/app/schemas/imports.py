from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import ClassVar, Final

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.money import parse_money_input
from app.schemas.transaction import TransactionResponse, TransactionType

ALLOWED_CSV_DELIMITERS: Final[frozenset[str]] = frozenset({",", ";", "\t"})
MAX_CSV_IMPORT_ROWS: Final[int] = 1000


class CsvAmountMode(StrEnum):
    SIGNED = "signed"
    DEBIT_CREDIT = "debit_credit"
    TYPE_COLUMN = "type_column"


class CsvDateFormat(StrEnum):
    ISO = "YYYY-MM-DD"
    EU_SLASH = "DD/MM/YYYY"
    US_SLASH = "MM/DD/YYYY"
    EU_DOT = "DD.MM.YYYY"
    EU_DASH = "DD-MM-YYYY"


class CsvDecimalSeparator(StrEnum):
    DOT = "."
    COMMA = ","


class CsvPreviewRowStatus(StrEnum):
    READY = "ready"
    DUPLICATE = "duplicate"
    SKIPPED = "skipped"
    ERROR = "error"


class CsvColumnMapping(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    date_column: str = Field(min_length=1, max_length=200)
    description_column: str = Field(min_length=1, max_length=200)
    amount_mode: CsvAmountMode = CsvAmountMode.SIGNED
    amount_column: str | None = Field(default=None, max_length=200)
    debit_column: str | None = Field(default=None, max_length=200)
    credit_column: str | None = Field(default=None, max_length=200)
    type_column: str | None = Field(default=None, max_length=200)
    category_column: str | None = Field(default=None, max_length=200)
    notes_column: str | None = Field(default=None, max_length=200)
    invert_sign: bool = False

    @field_validator("date_column", "description_column")
    @classmethod
    def normalize_required_column(cls, value: str) -> str:
        stripped: str = value.strip()
        if not stripped:
            raise ValueError("Column name must not be blank.")
        return stripped

    @field_validator(
        "amount_column",
        "debit_column",
        "credit_column",
        "type_column",
        "category_column",
        "notes_column",
    )
    @classmethod
    def normalize_optional_column(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped: str = value.strip()
        return stripped if stripped else None

    @model_validator(mode="after")
    def validate_amount_mode_columns(self) -> CsvColumnMapping:
        if self.amount_mode is CsvAmountMode.SIGNED:
            if self.amount_column is None:
                raise ValueError(
                    "Signed amount mode requires amount_column.",
                )
        elif self.amount_mode is CsvAmountMode.DEBIT_CREDIT:
            if self.debit_column is None or self.credit_column is None:
                raise ValueError(
                    "Debit/credit mode requires both debit_column and credit_column.",
                )
            if self.debit_column == self.credit_column:
                raise ValueError(
                    "debit_column and credit_column must be different.",
                )
        elif self.amount_mode is CsvAmountMode.TYPE_COLUMN:
            if self.amount_column is None or self.type_column is None:
                raise ValueError(
                    "Type-column mode requires both type_column and amount_column.",
                )
        return self


class CsvImportOptions(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    account_id: uuid.UUID | None = None
    delimiter: str | None = None
    date_format: CsvDateFormat | None = None
    decimal_separator: CsvDecimalSeparator = CsvDecimalSeparator.DOT
    mapping: CsvColumnMapping | None = None
    default_expense_category_id: uuid.UUID | None = None
    default_income_category_id: uuid.UUID | None = None

    @field_validator("delimiter")
    @classmethod
    def validate_delimiter(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if value not in ALLOWED_CSV_DELIMITERS:
            raise ValueError(
                "Delimiter must be a comma (','), semicolon (';'), or tab ('\\t').",
            )
        return value


class CsvPreviewRow(BaseModel):
    row_number: int
    status: CsvPreviewRowStatus
    selected: bool
    transaction_type: TransactionType | None
    transaction_date: date | None
    amount: str | None
    description: str | None
    notes: str | None
    raw_category: str | None
    category_id: uuid.UUID | None
    category_name: str | None
    is_in_file_duplicate: bool
    errors: list[str]
    warnings: list[str]


class CsvPreviewSummary(BaseModel):
    total_rows: int
    ready_count: int
    duplicate_count: int
    skipped_count: int
    error_count: int
    in_file_duplicate_count: int


class CsvPreviewResponse(BaseModel):
    filename: str
    detected_delimiter: str
    detected_date_format: CsvDateFormat
    decimal_separator: CsvDecimalSeparator
    headers: list[str]
    sample_rows: list[list[str]]
    suggested_mapping: CsvColumnMapping | None
    applied_mapping: CsvColumnMapping | None
    account_id: uuid.UUID | None
    currency: str
    summary: CsvPreviewSummary
    rows: list[CsvPreviewRow]


class CsvCommitRowInput(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    row_number: int = Field(ge=1)
    transaction_type: TransactionType
    transaction_date: date
    amount: Decimal
    description: str = Field(min_length=1, max_length=200)
    notes: str | None = Field(default=None, max_length=1000)
    category_id: uuid.UUID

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
    def validate_commit_row(self) -> CsvCommitRowInput:
        if self.transaction_type is TransactionType.TRANSFER:
            raise ValueError(
                "Transfer rows cannot be imported into a single target account.",
            )
        if self.amount <= Decimal("0"):
            raise ValueError("Transaction amount must be strictly positive.")
        return self


class CsvCommitRequest(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    account_id: uuid.UUID
    skip_duplicates: bool = True
    rows: list[CsvCommitRowInput] = Field(
        min_length=1,
        max_length=MAX_CSV_IMPORT_ROWS,
    )


class CsvCommitResponse(BaseModel):
    account_id: uuid.UUID
    currency: str
    imported_count: int
    skipped_duplicate_count: int
    transactions: list[TransactionResponse]
