from datetime import date
from decimal import Decimal

import pytest

from app.core.errors import AppError
from app.schemas.imports import (
    CsvAmountMode,
    CsvDateFormat,
    CsvDecimalSeparator,
)
from app.services.imports import (
    decode_csv_bytes,
    detect_csv_delimiter,
    detect_date_format,
    parse_csv_date,
    parse_csv_decimal,
    parse_csv_table,
    suggest_column_mapping,
)


def test_parse_csv_decimal_dot_default_and_guards() -> None:
    assert parse_csv_decimal(
        "45.50",
        decimal_separator=CsvDecimalSeparator.DOT,
    ) == Decimal("45.50")
    assert parse_csv_decimal(
        "-1,234.56",
        decimal_separator=CsvDecimalSeparator.DOT,
    ) == Decimal("-1234.56")
    assert parse_csv_decimal(
        "($45.50)",
        decimal_separator=CsvDecimalSeparator.DOT,
    ) == Decimal("-45.50")
    assert parse_csv_decimal(
        "EUR 99.00",
        decimal_separator=CsvDecimalSeparator.DOT,
    ) == Decimal("99.00")
    assert parse_csv_decimal("   ", decimal_separator=CsvDecimalSeparator.DOT) is None

    # Comma-decimal values must be rejected (not silently scaled x100) in dot mode
    with pytest.raises(ValueError, match="decimal format"):
        parse_csv_decimal("45,50", decimal_separator=CsvDecimalSeparator.DOT)


def test_parse_csv_decimal_comma_and_guards() -> None:
    assert parse_csv_decimal(
        "45,50",
        decimal_separator=CsvDecimalSeparator.COMMA,
    ) == Decimal("45.50")
    assert parse_csv_decimal(
        "-1.234,56 €",
        decimal_separator=CsvDecimalSeparator.COMMA,
    ) == Decimal("-1234.56")

    # Dot-decimal values must be rejected in comma mode
    with pytest.raises(ValueError, match="decimal format"):
        parse_csv_decimal("45.50", decimal_separator=CsvDecimalSeparator.COMMA)


def test_parse_csv_date_and_detection() -> None:
    assert parse_csv_date(
        "2026-12-15",
        date_format=CsvDateFormat.ISO,
    ) == date(2026, 12, 15)
    assert parse_csv_date(
        "15/12/2026",
        date_format=CsvDateFormat.EU_SLASH,
    ) == date(2026, 12, 15)
    assert parse_csv_date(
        "12/15/2026",
        date_format=CsvDateFormat.US_SLASH,
    ) == date(2026, 12, 15)

    with pytest.raises(ValueError):
        parse_csv_date("2026-12-15", date_format=CsvDateFormat.EU_SLASH)

    headers: list[str] = ["Date", "Description", "Amount"]
    rows: list[tuple[int, list[str]]] = [
        (2, ["15/12/2026", "Coffee", "-3.50"]),
        (3, ["20/12/2026", "Rent", "-800.00"]),
    ]
    assert (
        detect_date_format(headers, rows, date_column="Date") is CsvDateFormat.EU_SLASH
    )


def test_decode_delimiter_and_mapping_suggestions() -> None:
    bom_csv: bytes = b"\xef\xbb\xbfDate;Description;Debit;Credit\r\n"
    text: str = decode_csv_bytes(bom_csv)
    assert text.startswith("Date;")
    assert detect_csv_delimiter(text) == ";"

    headers, _ = parse_csv_table(text, delimiter=";")
    mapping = suggest_column_mapping(headers)
    assert mapping is not None
    assert mapping.amount_mode is CsvAmountMode.DEBIT_CREDIT
    assert mapping.debit_column == "Debit"
    assert mapping.credit_column == "Credit"

    amvenor_headers: list[str] = [
        "id",
        "transaction_date",
        "transaction_type",
        "amount",
        "currency",
        "description",
        "account_name",
        "destination_account_name",
        "category_name",
        "is_split",
        "split_memo",
        "notes",
        "created_at",
    ]
    amvenor_map = suggest_column_mapping(amvenor_headers)
    assert amvenor_map is not None
    assert amvenor_map.amount_mode is CsvAmountMode.TYPE_COLUMN
    assert amvenor_map.date_column == "transaction_date"
    assert amvenor_map.type_column == "transaction_type"
    assert amvenor_map.amount_column == "amount"
    assert amvenor_map.category_column == "category_name"
    assert amvenor_map.notes_column == "notes"


def test_decode_csv_rejects_binary_and_empty() -> None:
    with pytest.raises(AppError) as empty_exc:
        decode_csv_bytes(b"")
    assert empty_exc.value.code == "empty_csv"

    with pytest.raises(AppError) as bin_exc:
        decode_csv_bytes(b"\x89PNG\r\n\x1a\n\x00\x00")
    assert bin_exc.value.code == "invalid_csv"
