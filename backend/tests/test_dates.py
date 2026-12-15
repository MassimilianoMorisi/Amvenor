from datetime import date

import pytest

from app.core.dates import (
    advance_recurring_date,
    get_previous_month,
    parse_month_range,
)
from app.models.recurring import RecurrenceFrequency


def test_parse_month_range_and_previous_month() -> None:
    month, start, end, next_start = parse_month_range("2026-02")
    assert month == "2026-02"
    assert start == date(2026, 2, 1)
    assert end == date(2026, 2, 28)
    assert next_start == date(2026, 3, 1)

    assert get_previous_month("2026-01") == "2025-12"
    assert get_previous_month("2026-12") == "2026-11"


def test_advance_recurring_date_prevents_month_end_and_leap_year_drift() -> None:
    jan_31: date = date(2026, 1, 31)
    feb: date = advance_recurring_date(
        start_date=jan_31,
        current_date=jan_31,
        frequency=RecurrenceFrequency.MONTHLY,
        interval=1,
    )
    mar: date = advance_recurring_date(
        start_date=jan_31,
        current_date=feb,
        frequency=RecurrenceFrequency.MONTHLY,
        interval=1,
    )
    apr: date = advance_recurring_date(
        start_date=jan_31,
        current_date=mar,
        frequency=RecurrenceFrequency.MONTHLY,
        interval=1,
    )
    may: date = advance_recurring_date(
        start_date=jan_31,
        current_date=apr,
        frequency=RecurrenceFrequency.MONTHLY,
        interval=1,
    )
    assert (feb, mar, apr, may) == (
        date(2026, 2, 28),
        date(2026, 3, 31),
        date(2026, 4, 30),
        date(2026, 5, 31),
    )

    leap_start: date = date(2024, 2, 29)
    y2025: date = advance_recurring_date(
        start_date=leap_start,
        current_date=leap_start,
        frequency=RecurrenceFrequency.YEARLY,
        interval=1,
    )
    y2028: date = advance_recurring_date(
        start_date=leap_start,
        current_date=date(2027, 2, 28),
        frequency=RecurrenceFrequency.YEARLY,
        interval=1,
    )
    assert y2025 == date(2025, 2, 28)
    assert y2028 == date(2028, 2, 29)

    # Daily & weekly intervals
    assert advance_recurring_date(
        start_date=date(2026, 12, 1),
        current_date=date(2026, 12, 1),
        frequency=RecurrenceFrequency.DAILY,
        interval=3,
    ) == date(2026, 12, 4)
    assert advance_recurring_date(
        start_date=date(2026, 12, 1),
        current_date=date(2026, 12, 1),
        frequency=RecurrenceFrequency.WEEKLY,
        interval=2,
    ) == date(2026, 12, 15)

    with pytest.raises(ValueError):
        advance_recurring_date(
            start_date=date(2026, 12, 1),
            current_date=date(2026, 12, 1),
            frequency=RecurrenceFrequency.DAILY,
            interval=0,
        )
