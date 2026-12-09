import re
from typing import ClassVar, Final

from pydantic import BaseModel, ConfigDict, Field, field_validator

EMAIL_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
)
MAX_EMAIL_LENGTH: Final[int] = 320
MAX_EMAIL_LOCAL_LENGTH: Final[int] = 64


def normalize_and_validate_email(value: str) -> str:
    normalized: str = value.strip().lower()
    if not normalized or len(normalized) > MAX_EMAIL_LENGTH:
        raise ValueError("Invalid email address.")
    if ".." in normalized or not EMAIL_PATTERN.match(normalized):
        raise ValueError("Invalid email address.")

    local_part: str
    domain_part: str
    local_part, domain_part = normalized.split("@", maxsplit=1)
    if (
        not local_part
        or len(local_part) > MAX_EMAIL_LOCAL_LENGTH
        or local_part.startswith(".")
        or local_part.endswith(".")
        or domain_part.startswith(".")
        or domain_part.endswith(".")
    ):
        raise ValueError("Invalid email address.")
    return normalized


class RegisterRequest(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    email: str
    password: str = Field(min_length=12, max_length=128)
    display_name: str | None = Field(default=None, max_length=100)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return normalize_and_validate_email(value)

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Password must not be blank.")
        return value

    @field_validator("display_name")
    @classmethod
    def normalize_display_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped: str = value.strip()
        return stripped if stripped else None


class LoginRequest(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    email: str
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        return normalize_and_validate_email(value)
