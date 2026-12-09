from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
from typing import Final, Literal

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

ZERO_DECIMAL_CURRENCIES: Final[frozenset[str]] = frozenset({"JPY", "KRW"})
MAX_MONEY_AMOUNT: Final[Decimal] = Decimal("999999999999.99")


def get_currency_scale(currency: str) -> int:
    return 0 if currency in ZERO_DECIMAL_CURRENCIES else 2


def parse_money_input(value: object) -> Decimal:
    """Parse a user-supplied monetary amount without floating-point conversion."""
    if isinstance(value, bool):
        raise ValueError("Amount must be a decimal string.")
    if isinstance(value, float):
        raise ValueError(
            "Floating-point numbers are not allowed; send amount as a decimal string.",
        )

    amount: Decimal
    if isinstance(value, Decimal):
        amount = value
    elif isinstance(value, int):
        amount = Decimal(value)
    elif isinstance(value, str):
        stripped: str = value.strip()
        if not stripped or "e" in stripped.lower():
            raise ValueError("Invalid decimal amount format.")
        try:
            amount = Decimal(stripped)
        except InvalidOperation as exc:
            raise ValueError("Invalid decimal amount format.") from exc
    else:
        raise ValueError("Amount must be a decimal string.")

    if not amount.is_finite():
        raise ValueError("Amount must be a finite number.")
    if abs(amount) > MAX_MONEY_AMOUNT:
        raise ValueError("Amount exceeds maximum supported value.")
    return amount


def validate_money_precision(amount: Decimal, currency: str) -> Decimal:
    """Reject over-precision inputs and quantize to the currency's minor-unit scale."""
    if not amount.is_finite():
        raise ValueError("Amount must be a finite number.")
    if abs(amount) > MAX_MONEY_AMOUNT:
        raise ValueError("Amount exceeds maximum supported value.")

    scale: int = get_currency_scale(currency)
    exponent: int | Literal["n", "N", "F"] = amount.as_tuple().exponent
    if not isinstance(exponent, int):
        raise ValueError("Amount must be a finite number.")
    if exponent < -scale:
        raise ValueError(
            f"Currency {currency} allows at most {scale} decimal places.",
        )

    quantizer: Decimal = Decimal(1) if scale == 0 else Decimal(10) ** -scale
    quantized: Decimal = amount.quantize(quantizer, rounding=ROUND_HALF_EVEN)
    if quantized == Decimal(0):
        return Decimal(0).quantize(quantizer)
    return quantized


def format_money(amount: Decimal, currency: str) -> str:
    """Format a Decimal amount as a fixed-scale decimal string for JSON responses."""
    scale: int = get_currency_scale(currency)
    quantizer: Decimal = Decimal(1) if scale == 0 else Decimal(10) ** -scale
    quantized: Decimal = amount.quantize(quantizer, rounding=ROUND_HALF_EVEN)
    if quantized == Decimal(0):
        quantized = Decimal(0).quantize(quantizer)
    return f"{quantized:f}"
