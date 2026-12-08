from __future__ import annotations

import uuid
from datetime import datetime
from typing import ClassVar, Final

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.user import User

SUPPORTED_CURRENCIES: Final[frozenset[str]] = frozenset(
    {
        "AED",
        "AUD",
        "BGN",
        "BRL",
        "CAD",
        "CHF",
        "CNY",
        "CZK",
        "DKK",
        "EUR",
        "GBP",
        "HKD",
        "HUF",
        "ILS",
        "INR",
        "JPY",
        "KRW",
        "MXN",
        "NOK",
        "NZD",
        "PLN",
        "RON",
        "SAR",
        "SEK",
        "SGD",
        "TRY",
        "USD",
        "ZAR",
    },
)


class UserResponse(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str | None
    base_currency: str | None
    onboarding_completed: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_user(cls, user: User) -> UserResponse:
        return cls(
            id=user.id,
            email=user.email,
            display_name=user.display_name,
            base_currency=user.base_currency,
            onboarding_completed=user.base_currency is not None,
            created_at=user.created_at,
            updated_at=user.updated_at,
        )


class UpdateProfileRequest(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, max_length=100)
    base_currency: str | None = None

    @field_validator("display_name")
    @classmethod
    def normalize_display_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped: str = value.strip()
        return stripped if stripped else None

    @field_validator("base_currency")
    @classmethod
    def validate_base_currency(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("Base currency cannot be null.")
        normalized: str = value.strip().upper()
        if normalized not in SUPPORTED_CURRENCIES:
            raise ValueError("Unsupported ISO 4217 currency code.")
        return normalized
