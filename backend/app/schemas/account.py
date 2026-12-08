from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.money import SUPPORTED_CURRENCIES, format_money, parse_money_input
from app.models.account import USER_ACCOUNT_TYPES, Account, AccountType


class CreateAccountRequest(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    account_type: AccountType
    opening_balance: Decimal = Field(default=Decimal("0"))
    opening_balance_date: date | None = None
    currency: str | None = None

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        stripped: str = value.strip()
        if not stripped:
            raise ValueError("Account name must not be blank.")
        return stripped

    @field_validator("account_type")
    @classmethod
    def validate_user_account_type(cls, value: AccountType) -> AccountType:
        if value not in USER_ACCOUNT_TYPES:
            raise ValueError("Account type must be cash, bank, or credit_card.")
        return value

    @field_validator("opening_balance", mode="before")
    @classmethod
    def validate_opening_balance(cls, value: object) -> Decimal:
        return parse_money_input(value)

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized: str = value.strip().upper()
        if normalized not in SUPPORTED_CURRENCIES:
            raise ValueError("Unsupported ISO 4217 currency code.")
        return normalized


class UpdateAccountRequest(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=100)
    is_archived: bool | None = None

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped: str = value.strip()
        if not stripped:
            raise ValueError("Account name must not be blank.")
        return stripped


class AccountResponse(BaseModel):
    id: uuid.UUID
    name: str
    account_type: AccountType
    currency: str
    balance: str
    is_archived: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_account(cls, account: Account, *, balance: Decimal) -> AccountResponse:
        return cls(
            id=account.id,
            name=account.name,
            account_type=AccountType(account.account_type),
            currency=account.currency,
            balance=format_money(balance, account.currency),
            is_archived=account.is_archived,
            created_at=account.created_at,
            updated_at=account.updated_at,
        )
