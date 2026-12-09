from decimal import Decimal

import pytest

from app.core.money import (
    format_money,
    get_currency_scale,
    parse_money_input,
    validate_money_precision,
)


def test_currency_scales() -> None:
    assert get_currency_scale("EUR") == 2
    assert get_currency_scale("USD") == 2
    assert get_currency_scale("JPY") == 0
    assert get_currency_scale("KRW") == 0


def test_parse_money_input_accepts_decimal_strings_and_rejects_floats() -> None:
    assert parse_money_input("125.50") == Decimal("125.50")
    assert parse_money_input("-40") == Decimal("-40")
    assert parse_money_input(Decimal("0.01")) == Decimal("0.01")
    assert parse_money_input(0) == Decimal("0")

    invalid_inputs: list[object] = [
        12.34,
        True,
        False,
        "",
        "   ",
        "1e2",
        "NaN",
        "Infinity",
        "abc",
        "1000000000000.00",
    ]
    for raw in invalid_inputs:
        with pytest.raises(ValueError):
            parse_money_input(raw)


def test_validate_money_precision_and_formatting() -> None:
    assert validate_money_precision(Decimal("10"), "EUR") == Decimal("10.00")
    assert validate_money_precision(Decimal("10.5"), "EUR") == Decimal("10.50")
    assert validate_money_precision(Decimal("1500"), "JPY") == Decimal("1500")
    assert format_money(Decimal("-0.0000"), "EUR") == "0.00"
    assert format_money(Decimal("42.5"), "EUR") == "42.50"
    assert format_money(Decimal("1500.0000"), "JPY") == "1500"

    with pytest.raises(ValueError):
        validate_money_precision(Decimal("10.500"), "EUR")
    with pytest.raises(ValueError):
        validate_money_precision(Decimal("10.501"), "EUR")
    with pytest.raises(ValueError):
        validate_money_precision(Decimal("1500.5"), "JPY")
