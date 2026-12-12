import re
from datetime import date, timedelta
from http import HTTPStatus
from typing import Final

from app.core.errors import AppError, ValidationErrorItem

MONTH_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[1-9]\d{3}-(0[1-9]|1[0-2])$")


def parse_month_range(month: str | None) -> tuple[str, date, date, date]:
    """Return (YYYY-MM, period_start, period_end, next_month_start)."""
    year: int
    month_num: int
    if month is None:
        today: date = date.today()
        year = today.year
        month_num = today.month
    else:
        stripped: str = month.strip()
        if not MONTH_PATTERN.match(stripped):
            raise AppError(
                status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                code="validation_error",
                message="Request validation failed.",
                details=[
                    ValidationErrorItem(
                        field="query.month",
                        message="Month must be in YYYY-MM format.",
                        type="value_error",
                    ),
                ],
            )
        year_part: str
        month_part: str
        year_part, month_part = stripped.split("-", maxsplit=1)
        year = int(year_part)
        month_num = int(month_part)

    normalized_month: str = f"{year:04d}-{month_num:02d}"
    period_start: date = date(year, month_num, 1)
    next_month_start: date = (
        date(year + 1, 1, 1) if month_num == 12 else date(year, month_num + 1, 1)
    )
    period_end: date = next_month_start - timedelta(days=1)
    return normalized_month, period_start, period_end, next_month_start


def get_previous_month(month: str) -> str:
    """Return the YYYY-MM string immediately preceding the given YYYY-MM month."""
    year_part: str
    month_part: str
    year_part, month_part = month.split("-", maxsplit=1)
    year: int = int(year_part)
    month_num: int = int(month_part)
    if month_num == 1:
        return f"{year - 1:04d}-12"
    return f"{year:04d}-{month_num - 1:02d}"
