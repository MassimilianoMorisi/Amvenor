import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from app.models.account import AccountType
from app.models.ledger import JournalEntryType
from app.schemas.account import AccountResponse
from app.schemas.category import CategoryResponse
from app.schemas.transaction import TransactionResponse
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
    schema_version: Literal["1.2"] = "1.2"
    exported_at: datetime
    user: UserResponse
    accounts: list[AccountResponse]
    categories: list[CategoryResponse]
    budgets: list[ExportBudget]
    transactions: list[TransactionResponse]
    journal_entries: list[ExportJournalEntry]
