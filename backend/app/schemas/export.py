import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from app.models.account import AccountType
from app.models.ledger import JournalEntryType
from app.models.recurring import RecurrenceFrequency
from app.schemas.account import AccountResponse
from app.schemas.category import CategoryResponse
from app.schemas.transaction import TransactionResponse, TransactionType
from app.schemas.user import UserResponse


class ExportBudget(BaseModel):
    id: uuid.UUID
    category_id: uuid.UUID
    category_name: str
    month: str
    currency: str
    amount: str
    created_at: datetime
    updated_at: datetime


class ExportRecurringRule(BaseModel):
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
    created_at: datetime
    updated_at: datetime


class ExportJournalLine(BaseModel):
    id: uuid.UUID
    account_id: uuid.UUID
    account_name: str
    account_type: AccountType
    is_system_account: bool
    category_id: uuid.UUID | None
    category_name: str | None
    currency: str
    amount: str
    memo: str | None
    line_order: int


class ExportJournalEntry(BaseModel):
    id: uuid.UUID
    entry_type: JournalEntryType
    transaction_date: date
    description: str
    notes: str | None
    reverses_entry_id: uuid.UUID | None
    supersedes_entry_id: uuid.UUID | None
    created_at: datetime
    lines: list[ExportJournalLine]


class FullDataExportResponse(BaseModel):
    schema_version: Literal["1.3"] = "1.3"
    exported_at: datetime
    user: UserResponse
    accounts: list[AccountResponse]
    categories: list[CategoryResponse]
    budgets: list[ExportBudget]
    recurring_rules: list[ExportRecurringRule]
    transactions: list[TransactionResponse]
    journal_entries: list[ExportJournalEntry]
