import csv
import io
import re
import uuid
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from http import HTTPStatus
from typing import Final

from sqlalchemy import exists, select
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

from app.core.errors import AppError, ValidationErrorItem
from app.core.money import (
    MAX_MONEY_AMOUNT,
    SUPPORTED_CURRENCIES,
    format_money,
    validate_money_precision,
)
from app.models.account import Account
from app.models.category import Category, CategoryKind
from app.models.ledger import JournalEntry, JournalEntryType, JournalLine
from app.models.user import User
from app.schemas.imports import (
    MAX_CSV_IMPORT_ROWS,
    CsvAmountMode,
    CsvColumnMapping,
    CsvCommitRequest,
    CsvCommitResponse,
    CsvDateFormat,
    CsvDecimalSeparator,
    CsvImportOptions,
    CsvPreviewResponse,
    CsvPreviewRow,
    CsvPreviewRowStatus,
    CsvPreviewSummary,
)
from app.schemas.transaction import (
    TransactionPayload,
    TransactionResponse,
    TransactionType,
)
from app.services.transaction import (
    load_transaction_response,
    stage_manual_transaction,
)

MAX_CSV_FILE_BYTES: Final[int] = 2 * 1024 * 1024  # 2 MiB
SAMPLE_ROW_LIMIT: Final[int] = 5
MAX_DESCRIPTION_LENGTH: Final[int] = 200
MAX_NOTES_LENGTH: Final[int] = 1000

DATE_FORMAT_STRPTIME: Final[dict[CsvDateFormat, str]] = {
    CsvDateFormat.ISO: "%Y-%m-%d",
    CsvDateFormat.EU_SLASH: "%d/%m/%Y",
    CsvDateFormat.US_SLASH: "%m/%d/%Y",
    CsvDateFormat.EU_DOT: "%d.%m.%Y",
    CsvDateFormat.EU_DASH: "%d-%m-%Y",
}

DATE_FORMAT_ORDER: Final[tuple[CsvDateFormat, ...]] = (
    CsvDateFormat.ISO,
    CsvDateFormat.EU_SLASH,
    CsvDateFormat.US_SLASH,
    CsvDateFormat.EU_DOT,
    CsvDateFormat.EU_DASH,
)

DOT_WITH_THOUSANDS_RE: Final[re.Pattern[str]] = re.compile(
    r"^\d{1,3}(,\d{3})+(\.\d+)?$",
)
DOT_PLAIN_RE: Final[re.Pattern[str]] = re.compile(r"^(\d+(\.\d+)?|\.\d+)$")
COMMA_WITH_THOUSANDS_RE: Final[re.Pattern[str]] = re.compile(
    r"^\d{1,3}(\.\d{3})+(,\d+)?$",
)
COMMA_PLAIN_RE: Final[re.Pattern[str]] = re.compile(r"^(\d+(,\d+)?|,\d+)$")

CURRENCY_SYMBOLS: Final[str] = "€$£¥₹₩"

DATE_HEADER_ALIASES: Final[tuple[str, ...]] = (
    "transaction date",
    "date",
    "booking date",
    "value date",
    "posting date",
    "trans date",
)
DESCRIPTION_HEADER_ALIASES: Final[tuple[str, ...]] = (
    "description",
    "payee",
    "merchant",
    "memo",
    "narrative",
    "details",
    "title",
    "name",
)
TYPE_HEADER_ALIASES: Final[tuple[str, ...]] = (
    "transaction type",
    "type",
    "direction",
)
AMOUNT_HEADER_ALIASES: Final[tuple[str, ...]] = (
    "amount",
    "value",
    "total",
    "sum",
)
DEBIT_HEADER_ALIASES: Final[tuple[str, ...]] = (
    "debit",
    "withdrawal",
    "outflow",
    "expense",
)
CREDIT_HEADER_ALIASES: Final[tuple[str, ...]] = (
    "credit",
    "deposit",
    "inflow",
    "income",
)
CATEGORY_HEADER_ALIASES: Final[tuple[str, ...]] = (
    "category name",
    "category",
)
NOTES_HEADER_ALIASES: Final[tuple[str, ...]] = (
    "notes",
    "note",
    "reference",
    "comment",
)

INCOME_TYPE_TOKENS: Final[frozenset[str]] = frozenset(
    {"income", "credit", "cr", "inflow", "deposit"},
)
EXPENSE_TYPE_TOKENS: Final[frozenset[str]] = frozenset(
    {"expense", "debit", "dr", "outflow", "withdrawal"},
)
TRANSFER_TYPE_TOKENS: Final[frozenset[str]] = frozenset({"transfer"})

type DuplicateFingerprint = tuple[date, TransactionType, str, str]


def _normalize_header_key(header: str) -> str:
    return " ".join(header.strip().lower().replace("_", " ").replace("-", " ").split())


def normalize_description_for_dedup(description: str) -> str:
    return " ".join(description.strip().lower().split())


def _strip_currency_affixes(text: str) -> str:
    cleaned: str = text.strip().strip(CURRENCY_SYMBOLS).strip()
    upper_cleaned: str = cleaned.upper()
    for code in SUPPORTED_CURRENCIES:
        if upper_cleaned.startswith(code) and (
            len(cleaned) == len(code) or not cleaned[len(code)].isalpha()
        ):
            cleaned = cleaned[len(code) :].strip()
            upper_cleaned = cleaned.upper()
            break
    for code in SUPPORTED_CURRENCIES:
        if upper_cleaned.endswith(code) and (
            len(cleaned) == len(code) or not cleaned[: -len(code)][-1].isalpha()
        ):
            cleaned = cleaned[: -len(code)].strip()
            break
    return cleaned.strip(CURRENCY_SYMBOLS).strip()


def parse_csv_decimal(
    raw_value: str,
    *,
    decimal_separator: CsvDecimalSeparator,
) -> Decimal | None:
    cleaned: str = (
        raw_value.replace("\u00a0", " ")
        .replace("\u202f", " ")
        .replace("\u2212", "-")
        .replace("\u2013", "-")
        .replace("\u2014", "-")
        .strip()
    )
    if not cleaned:
        return None

    is_paren_negative: bool = False
    if cleaned.startswith("(") and cleaned.endswith(")"):
        is_paren_negative = True
        cleaned = cleaned[1:-1].strip()

    cleaned = _strip_currency_affixes(cleaned)
    if not cleaned:
        raise ValueError("Invalid numeric amount.")

    explicit_sign: int = 1
    if cleaned.startswith("-"):
        if is_paren_negative:
            raise ValueError("Ambiguous negative sign in amount.")
        explicit_sign = -1
        cleaned = cleaned[1:].strip()
    elif cleaned.startswith("+"):
        if is_paren_negative:
            raise ValueError("Ambiguous sign in amount.")
        cleaned = cleaned[1:].strip()

    cleaned = _strip_currency_affixes(cleaned)
    if not cleaned or any(ch.isspace() for ch in cleaned):
        raise ValueError("Invalid numeric amount.")

    normalized_unsigned: str
    if decimal_separator is CsvDecimalSeparator.DOT:
        if "," in cleaned:
            if not DOT_WITH_THOUSANDS_RE.match(cleaned):
                raise ValueError(
                    "Invalid number for '.' decimal format "
                    "(switch to ',' if using comma decimals).",
                )
            normalized_unsigned = cleaned.replace(",", "")
        else:
            if not DOT_PLAIN_RE.match(cleaned):
                raise ValueError("Invalid numeric amount.")
            normalized_unsigned = cleaned
    else:
        if "." in cleaned:
            if not COMMA_WITH_THOUSANDS_RE.match(cleaned):
                raise ValueError(
                    "Invalid number for ',' decimal format "
                    "(switch to '.' if using dot decimals).",
                )
            normalized_unsigned = cleaned.replace(".", "").replace(",", ".")
        else:
            if not COMMA_PLAIN_RE.match(cleaned):
                raise ValueError("Invalid numeric amount.")
            normalized_unsigned = cleaned.replace(",", ".")

    if normalized_unsigned.startswith("."):
        normalized_unsigned = f"0{normalized_unsigned}"

    try:
        parsed: Decimal = Decimal(normalized_unsigned)
    except InvalidOperation as exc:
        raise ValueError("Invalid numeric amount.") from exc

    if not parsed.is_finite():
        raise ValueError("Amount must be a finite number.")
    if parsed > MAX_MONEY_AMOUNT:
        raise ValueError("Amount exceeds maximum supported value.")

    if is_paren_negative or explicit_sign < 0:
        return -parsed
    return parsed


def parse_csv_date(raw_value: str, *, date_format: CsvDateFormat) -> date:
    stripped: str = raw_value.strip()
    if not stripped:
        raise ValueError("Date is required.")
    fmt: str = DATE_FORMAT_STRPTIME[date_format]
    try:
        return datetime.strptime(stripped, fmt).date()
    except ValueError as exc:
        raise ValueError(
            f"Date {stripped!r} does not match format {date_format.value}.",
        ) from exc


def decode_csv_bytes(raw_bytes: bytes) -> str:
    if not raw_bytes:
        raise AppError(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            code="empty_csv",
            message="The uploaded CSV file is empty.",
        )
    if b"\x00" in raw_bytes:
        raise AppError(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            code="invalid_csv",
            message="The uploaded file appears to be binary rather than UTF-8 CSV.",
        )
    try:
        text: str = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise AppError(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            code="invalid_csv",
            message="CSV file must be UTF-8 encoded.",
        ) from exc

    if not text.strip():
        raise AppError(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            code="empty_csv",
            message="The uploaded CSV file is empty.",
        )
    return text


def detect_csv_delimiter(csv_text: str) -> str:
    sample: str = "\n".join(csv_text.splitlines()[:20])
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
        if dialect.delimiter in (",", ";", "\t"):
            return dialect.delimiter
    except csv.Error:
        pass

    first_line: str = next(
        (line for line in csv_text.splitlines() if line.strip()),
        "",
    )
    candidates: tuple[str, ...] = (",", ";", "\t")
    best_delim: str = ","
    best_count: int = first_line.count(",")
    for delim in candidates[1:]:
        count: int = first_line.count(delim)
        if count > best_count:
            best_delim = delim
            best_count = count
    return best_delim


def parse_csv_table(
    csv_text: str,
    *,
    delimiter: str,
) -> tuple[list[str], list[tuple[int, list[str]]]]:
    """Return (headers, list of (1-based file row_number, row_cells))."""
    reader = csv.reader(io.StringIO(csv_text, newline=""), delimiter=delimiter)
    try:
        raw_headers: list[str] = next(reader)
    except StopIteration as exc:
        raise AppError(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            code="empty_csv",
            message="The uploaded CSV file has no header row.",
        ) from exc

    headers: list[str] = [h.strip() for h in raw_headers]
    while headers and headers[-1] == "":
        headers.pop()

    if not headers or any(h == "" for h in headers):
        raise AppError(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            code="invalid_csv",
            message="CSV header row contains empty column names.",
        )

    seen_lower: set[str] = set()
    for header in headers:
        lowered: str = header.lower()
        if lowered in seen_lower:
            raise AppError(
                status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                code="invalid_csv",
                message=f"CSV header row contains duplicate column {header!r}.",
            )
        seen_lower.add(lowered)

    header_count: int = len(headers)
    data_rows: list[tuple[int, list[str]]] = []
    for row_number, raw_row in enumerate(reader, start=2):
        if all(cell.strip() == "" for cell in raw_row):
            continue
        if len(data_rows) >= MAX_CSV_IMPORT_ROWS:
            raise AppError(
                status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                code="csv_too_many_rows",
                message=(
                    f"CSV file exceeds the maximum of {MAX_CSV_IMPORT_ROWS} "
                    "rows per import."
                ),
            )
        padded: list[str] = raw_row[:header_count]
        if len(padded) < header_count:
            padded.extend([""] * (header_count - len(padded)))
        data_rows.append((row_number, padded))

    return headers, data_rows


def _match_header(
    headers: list[str],
    aliases: tuple[str, ...],
    *,
    exclude: set[str] | None = None,
) -> str | None:
    excluded: set[str] = exclude or set()
    normalized_pairs: list[tuple[str, str]] = [
        (h, _normalize_header_key(h)) for h in headers if h not in excluded
    ]
    for alias in aliases:
        for original, norm in normalized_pairs:
            if norm == alias:
                return original
    for alias in aliases:
        for original, norm in normalized_pairs:
            if alias in norm:
                return original
    return None


def suggest_column_mapping(headers: list[str]) -> CsvColumnMapping | None:
    used: set[str] = set()
    date_col: str | None = _match_header(headers, DATE_HEADER_ALIASES)
    if date_col is None:
        return None
    used.add(date_col)

    desc_col: str | None = _match_header(
        headers,
        DESCRIPTION_HEADER_ALIASES,
        exclude=used,
    )
    if desc_col is None:
        return None
    used.add(desc_col)

    type_col: str | None = _match_header(headers, TYPE_HEADER_ALIASES, exclude=used)
    amount_col: str | None = _match_header(
        headers,
        AMOUNT_HEADER_ALIASES,
        exclude=used,
    )
    debit_col: str | None = _match_header(
        headers,
        DEBIT_HEADER_ALIASES,
        exclude=used,
    )
    credit_col: str | None = _match_header(
        headers,
        CREDIT_HEADER_ALIASES,
        exclude=used | ({debit_col} if debit_col is not None else set()),
    )

    category_col: str | None = _match_header(
        headers,
        CATEGORY_HEADER_ALIASES,
        exclude=used,
    )
    notes_col: str | None = _match_header(
        headers,
        NOTES_HEADER_ALIASES,
        exclude=used | ({category_col} if category_col is not None else set()),
    )

    if type_col is not None and amount_col is not None and type_col != amount_col:
        return CsvColumnMapping(
            date_column=date_col,
            description_column=desc_col,
            amount_mode=CsvAmountMode.TYPE_COLUMN,
            amount_column=amount_col,
            type_column=type_col,
            category_column=category_col,
            notes_column=notes_col,
        )

    if debit_col is not None and credit_col is not None:
        return CsvColumnMapping(
            date_column=date_col,
            description_column=desc_col,
            amount_mode=CsvAmountMode.DEBIT_CREDIT,
            debit_column=debit_col,
            credit_column=credit_col,
            category_column=category_col,
            notes_column=notes_col,
        )

    if amount_col is not None:
        return CsvColumnMapping(
            date_column=date_col,
            description_column=desc_col,
            amount_mode=CsvAmountMode.SIGNED,
            amount_column=amount_col,
            category_column=category_col,
            notes_column=notes_col,
        )

    return None


def detect_date_format(
    headers: list[str],
    data_rows: list[tuple[int, list[str]]],
    *,
    date_column: str | None,
) -> CsvDateFormat:
    if date_column is None or date_column not in headers or not data_rows:
        return CsvDateFormat.ISO

    col_idx: int = headers.index(date_column)
    samples: list[str] = []
    for _, row in data_rows:
        val: str = row[col_idx].strip()
        if val:
            samples.append(val)
            if len(samples) >= 25:
                break

    if not samples:
        return CsvDateFormat.ISO

    best_format: CsvDateFormat = CsvDateFormat.ISO
    best_hits: int = -1
    for candidate in DATE_FORMAT_ORDER:
        fmt: str = DATE_FORMAT_STRPTIME[candidate]
        hits: int = 0
        for sample in samples:
            try:
                datetime.strptime(sample, fmt)
                hits += 1
            except ValueError:
                pass
        if hits > best_hits:
            best_hits = hits
            best_format = candidate
    return best_format


def _require_onboarded_currency(user: User) -> str:
    if user.base_currency is None:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="onboarding_required",
            message="Complete onboarding and select a base currency first.",
        )
    return user.base_currency


def _get_active_target_account(
    db: Session,
    *,
    user_id: uuid.UUID,
    account_id: uuid.UUID,
) -> Account:
    stmt: Select[Account] = select(Account).where(
        Account.id == account_id,
        Account.user_id == user_id,
        Account.is_system.is_(False),
    )
    account: Account | None = db.scalar(stmt)
    if account is None:
        raise AppError(
            status_code=HTTPStatus.NOT_FOUND,
            code="account_not_found",
            message="Account not found.",
        )
    if account.is_archived:
        raise AppError(
            status_code=HTTPStatus.CONFLICT,
            code="account_archived",
            message="Cannot import transactions into an archived account.",
        )
    return account


def _load_active_category_lookup(
    db: Session,
    *,
    user_id: uuid.UUID,
) -> tuple[
    dict[uuid.UUID, Category],
    dict[CategoryKind, dict[str, Category]],
]:
    stmt: Select[Category] = (
        select(Category)
        .where(
            Category.user_id == user_id,
            Category.is_archived.is_(False),
        )
        .order_by(
            Category.parent_id.is_not(None).asc(),
            Category.name.asc(),
            Category.id.asc(),
        )
    )
    categories: list[Category] = list(db.scalars(stmt).all())
    by_id: dict[uuid.UUID, Category] = {cat.id: cat for cat in categories}
    by_kind_and_name: dict[CategoryKind, dict[str, Category]] = {
        CategoryKind.INCOME: {},
        CategoryKind.EXPENSE: {},
    }

    for cat in categories:
        kind: CategoryKind = CategoryKind(cat.kind)
        bucket: dict[str, Category] = by_kind_and_name[kind]
        name_key: str = cat.name.strip().lower()
        bucket.setdefault(name_key, cat)
        if cat.parent_id is not None:
            parent: Category | None = by_id.get(cat.parent_id)
            if parent is not None:
                parent_key: str = parent.name.strip().lower()
                bucket[f"{parent_key} / {name_key}"] = cat
                bucket[f"{parent_key}/{name_key}"] = cat

    return by_id, by_kind_and_name


def _validate_default_category(
    categories_by_id: dict[uuid.UUID, Category],
    *,
    category_id: uuid.UUID | None,
    expected_kind: CategoryKind,
    field_name: str,
) -> Category | None:
    if category_id is None:
        return None
    category: Category | None = categories_by_id.get(category_id)
    if category is None:
        raise AppError(
            status_code=HTTPStatus.NOT_FOUND,
            code="category_not_found",
            message="Default category not found or archived.",
        )
    if CategoryKind(category.kind) is not expected_kind:
        raise AppError(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            code="category_kind_mismatch",
            message=(
                f"{field_name} must reference an active {expected_kind.value} category."
            ),
        )
    return category


def _validate_mapping_against_headers(
    mapping: CsvColumnMapping,
    headers: list[str],
) -> None:
    header_set: set[str] = set(headers)
    checks: list[tuple[str, str | None]] = [
        ("mapping.date_column", mapping.date_column),
        ("mapping.description_column", mapping.description_column),
        ("mapping.amount_column", mapping.amount_column),
        ("mapping.debit_column", mapping.debit_column),
        ("mapping.credit_column", mapping.credit_column),
        ("mapping.type_column", mapping.type_column),
        ("mapping.category_column", mapping.category_column),
        ("mapping.notes_column", mapping.notes_column),
    ]
    missing: list[ValidationErrorItem] = []
    for field_name, col_name in checks:
        if col_name is not None and col_name not in header_set:
            missing.append(
                ValidationErrorItem(
                    field=field_name,
                    message=f"Column {col_name!r} does not exist in CSV headers.",
                    type="value_error",
                ),
            )
    if missing:
        raise AppError(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            code="validation_error",
            message="Mapped columns do not match the CSV headers.",
            details=missing,
        )


def _load_existing_fingerprints(
    db: Session,
    *,
    user_id: uuid.UUID,
    account_id: uuid.UUID,
    currency: str,
    min_date: date,
    max_date: date,
) -> set[DuplicateFingerprint]:
    reversals = JournalEntry.__table__.alias("reversals")
    stmt = (
        select(
            JournalEntry.transaction_date,
            JournalEntry.entry_type,
            JournalLine.amount,
            JournalEntry.description,
        )
        .join(JournalLine, JournalLine.entry_id == JournalEntry.id)
        .where(
            JournalEntry.user_id == user_id,
            JournalEntry.entry_type.in_(
                (JournalEntryType.INCOME, JournalEntryType.EXPENSE),
            ),
            JournalEntry.transaction_date >= min_date,
            JournalEntry.transaction_date <= max_date,
            JournalLine.account_id == account_id,
            ~exists(
                select(reversals.c.id).where(
                    reversals.c.reverses_entry_id == JournalEntry.id,
                ),
            ),
        )
    )

    fingerprints: set[DuplicateFingerprint] = set()
    for row in db.execute(stmt).all():
        tx_date: date = row[0]
        tx_type: TransactionType = TransactionType(row[1])
        line_amount: Decimal = Decimal(row[2])
        description: str = row[3]
        fingerprints.add(
            (
                tx_date,
                tx_type,
                format_money(abs(line_amount), currency),
                normalize_description_for_dedup(description),
            ),
        )
    return fingerprints


def _parse_row_type_and_amount(
    row_by_header: dict[str, str],
    *,
    mapping: CsvColumnMapping,
    decimal_separator: CsvDecimalSeparator,
    currency: str,
) -> tuple[TransactionType | None, Decimal | None, list[str], bool]:
    """Return (tx_type, positive_amount, errors, is_skipped_transfer)."""
    errors: list[str] = []

    if mapping.amount_mode is CsvAmountMode.SIGNED:
        assert mapping.amount_column is not None
        raw_amount: str = row_by_header[mapping.amount_column]
        try:
            signed_val: Decimal | None = parse_csv_decimal(
                raw_amount,
                decimal_separator=decimal_separator,
            )
        except ValueError as exc:
            errors.append(str(exc))
            return None, None, errors, False

        if signed_val is None or signed_val == Decimal("0"):
            errors.append("Amount must be non-zero.")
            return None, None, errors, False

        if mapping.invert_sign:
            signed_val = -signed_val

        tx_type: TransactionType = (
            TransactionType.INCOME
            if signed_val > Decimal("0")
            else TransactionType.EXPENSE
        )
        magnitude: Decimal = abs(signed_val)
        try:
            quantized: Decimal = validate_money_precision(magnitude, currency)
        except ValueError as exc:
            errors.append(str(exc))
            return tx_type, None, errors, False
        return tx_type, quantized, errors, False

    if mapping.amount_mode is CsvAmountMode.DEBIT_CREDIT:
        assert mapping.debit_column is not None
        assert mapping.credit_column is not None
        try:
            debit_val: Decimal | None = parse_csv_decimal(
                row_by_header[mapping.debit_column],
                decimal_separator=decimal_separator,
            )
        except ValueError as exc:
            errors.append(f"Debit column: {exc}")
            debit_val = None
        try:
            credit_val: Decimal | None = parse_csv_decimal(
                row_by_header[mapping.credit_column],
                decimal_separator=decimal_separator,
            )
        except ValueError as exc:
            errors.append(f"Credit column: {exc}")
            credit_val = None

        if errors:
            return None, None, errors, False

        has_debit: bool = debit_val is not None and debit_val != Decimal("0")
        has_credit: bool = credit_val is not None and credit_val != Decimal("0")

        if has_debit and has_credit:
            errors.append("Both debit and credit columns are populated.")
            return None, None, errors, False
        if not has_debit and not has_credit:
            errors.append("Either debit or credit amount must be non-zero.")
            return None, None, errors, False

        if has_debit:
            assert debit_val is not None
            tx_type = TransactionType.EXPENSE
            magnitude = abs(debit_val)
        else:
            assert credit_val is not None
            tx_type = TransactionType.INCOME
            magnitude = abs(credit_val)

        try:
            quantized = validate_money_precision(magnitude, currency)
        except ValueError as exc:
            errors.append(str(exc))
            return tx_type, None, errors, False
        return tx_type, quantized, errors, False

    # CsvAmountMode.TYPE_COLUMN
    assert mapping.type_column is not None
    assert mapping.amount_column is not None
    raw_type: str = row_by_header[mapping.type_column].strip().lower()
    if raw_type in TRANSFER_TYPE_TOKENS:
        return TransactionType.TRANSFER, None, [], True
    if raw_type in INCOME_TYPE_TOKENS:
        tx_type = TransactionType.INCOME
    elif raw_type in EXPENSE_TYPE_TOKENS:
        tx_type = TransactionType.EXPENSE
    else:
        errors.append(
            f"Unsupported transaction type {row_by_header[mapping.type_column]!r}.",
        )
        return None, None, errors, False

    try:
        parsed_val: Decimal | None = parse_csv_decimal(
            row_by_header[mapping.amount_column],
            decimal_separator=decimal_separator,
        )
    except ValueError as exc:
        errors.append(str(exc))
        return tx_type, None, errors, False

    if parsed_val is None or parsed_val == Decimal("0"):
        errors.append("Amount must be non-zero.")
        return tx_type, None, errors, False

    try:
        quantized = validate_money_precision(abs(parsed_val), currency)
    except ValueError as exc:
        errors.append(str(exc))
        return tx_type, None, errors, False
    return tx_type, quantized, errors, False


def preview_csv_import(
    db: Session,
    *,
    user: User,
    filename: str,
    raw_bytes: bytes,
    options: CsvImportOptions,
) -> CsvPreviewResponse:
    base_currency: str = _require_onboarded_currency(user)

    target_account: Account | None = None
    if options.account_id is not None:
        target_account = _get_active_target_account(
            db,
            user_id=user.id,
            account_id=options.account_id,
        )

    currency: str = (
        target_account.currency if target_account is not None else base_currency
    )

    csv_text: str = decode_csv_bytes(raw_bytes)
    delimiter: str = options.delimiter or detect_csv_delimiter(csv_text)
    headers, data_rows = parse_csv_table(csv_text, delimiter=delimiter)
    sample_rows: list[list[str]] = [row for _, row in data_rows[:SAMPLE_ROW_LIMIT]]

    suggested_mapping: CsvColumnMapping | None = suggest_column_mapping(headers)
    applied_mapping: CsvColumnMapping | None = options.mapping or suggested_mapping

    date_column_for_detect: str | None = (
        applied_mapping.date_column if applied_mapping is not None else None
    )
    resolved_date_format: CsvDateFormat = options.date_format or detect_date_format(
        headers,
        data_rows,
        date_column=date_column_for_detect,
    )

    if options.mapping is not None:
        _validate_mapping_against_headers(options.mapping, headers)

    categories_by_id, categories_by_kind = _load_active_category_lookup(
        db,
        user_id=user.id,
    )
    default_expense_cat: Category | None = _validate_default_category(
        categories_by_id,
        category_id=options.default_expense_category_id,
        expected_kind=CategoryKind.EXPENSE,
        field_name="default_expense_category_id",
    )
    default_income_cat: Category | None = _validate_default_category(
        categories_by_id,
        category_id=options.default_income_category_id,
        expected_kind=CategoryKind.INCOME,
        field_name="default_income_category_id",
    )

    if applied_mapping is None or not data_rows:
        return CsvPreviewResponse(
            filename=filename,
            detected_delimiter=delimiter,
            detected_date_format=resolved_date_format,
            decimal_separator=options.decimal_separator,
            headers=headers,
            sample_rows=sample_rows,
            suggested_mapping=suggested_mapping,
            applied_mapping=applied_mapping,
            account_id=target_account.id if target_account is not None else None,
            currency=currency,
            summary=CsvPreviewSummary(
                total_rows=len(data_rows),
                ready_count=0,
                duplicate_count=0,
                skipped_count=0,
                error_count=0,
                in_file_duplicate_count=0,
            ),
            rows=[],
        )

    parsed_intermediate: list[
        tuple[
            int,
            TransactionType | None,
            date | None,
            Decimal | None,
            str | None,
            str | None,
            str | None,
            Category | None,
            list[str],
            list[str],
            bool,
        ]
    ] = []
    valid_dates: list[date] = []

    for row_number, cells in data_rows:
        row_by_header: dict[str, str] = dict(zip(headers, cells, strict=True))
        errors: list[str] = []
        warnings: list[str] = []

        tx_type: TransactionType | None
        amount_dec: Decimal | None
        amount_errors: list[str]
        is_skipped_transfer: bool
        tx_type, amount_dec, amount_errors, is_skipped_transfer = (
            _parse_row_type_and_amount(
                row_by_header,
                mapping=applied_mapping,
                decimal_separator=options.decimal_separator,
                currency=currency,
            )
        )
        errors.extend(amount_errors)

        tx_date: date | None = None
        try:
            tx_date = parse_csv_date(
                row_by_header[applied_mapping.date_column],
                date_format=resolved_date_format,
            )
            valid_dates.append(tx_date)
        except ValueError as exc:
            if not is_skipped_transfer:
                errors.append(str(exc))

        raw_desc: str = row_by_header[applied_mapping.description_column].strip()
        description: str | None = raw_desc if raw_desc else None
        if description is None and not is_skipped_transfer:
            errors.append("Description is required.")
        elif description is not None and len(description) > MAX_DESCRIPTION_LENGTH:
            description = description[:MAX_DESCRIPTION_LENGTH]
            warnings.append(
                f"Description truncated to {MAX_DESCRIPTION_LENGTH} characters.",
            )

        notes: str | None = None
        if applied_mapping.notes_column is not None:
            raw_notes: str = row_by_header[applied_mapping.notes_column].strip()
            if raw_notes:
                if len(raw_notes) > MAX_NOTES_LENGTH:
                    notes = raw_notes[:MAX_NOTES_LENGTH]
                    warnings.append(
                        f"Notes truncated to {MAX_NOTES_LENGTH} characters.",
                    )
                else:
                    notes = raw_notes

        raw_category: str | None = None
        if applied_mapping.category_column is not None:
            cat_cell: str = row_by_header[applied_mapping.category_column].strip()
            raw_category = cat_cell if cat_cell else None

        if is_skipped_transfer:
            warnings.append(
                "Transfer rows are skipped during single-account CSV import.",
            )
            parsed_intermediate.append(
                (
                    row_number,
                    TransactionType.TRANSFER,
                    tx_date,
                    None,
                    description,
                    notes,
                    raw_category,
                    None,
                    [],
                    warnings,
                    True,
                ),
            )
            continue

        resolved_category: Category | None = None
        if tx_type is TransactionType.INCOME or tx_type is TransactionType.EXPENSE:
            expected_kind: CategoryKind = (
                CategoryKind.INCOME
                if tx_type is TransactionType.INCOME
                else CategoryKind.EXPENSE
            )
            if raw_category is not None:
                resolved_category = categories_by_kind[expected_kind].get(
                    raw_category.lower(),
                )
                if resolved_category is None:
                    warnings.append(
                        f"Category {raw_category!r} did not match an active "
                        f"{expected_kind.value} category.",
                    )
            if resolved_category is None:
                resolved_category = (
                    default_income_cat
                    if expected_kind is CategoryKind.INCOME
                    else default_expense_cat
                )
            if resolved_category is None:
                errors.append(
                    "Category is required (assign one or pick a default category).",
                )

        parsed_intermediate.append(
            (
                row_number,
                tx_type,
                tx_date,
                amount_dec,
                description,
                notes,
                raw_category,
                resolved_category,
                errors,
                warnings,
                False,
            ),
        )

    existing_fingerprints: set[DuplicateFingerprint] = set()
    if target_account is not None and valid_dates:
        existing_fingerprints = _load_existing_fingerprints(
            db,
            user_id=user.id,
            account_id=target_account.id,
            currency=currency,
            min_date=min(valid_dates),
            max_date=max(valid_dates),
        )

    seen_in_file: set[DuplicateFingerprint] = set()
    preview_rows: list[CsvPreviewRow] = []
    ready_count: int = 0
    duplicate_count: int = 0
    skipped_count: int = 0
    error_count: int = 0
    in_file_duplicate_count: int = 0

    for (
        row_number,
        tx_type,
        tx_date,
        amount_dec,
        description,
        notes,
        raw_category,
        resolved_category,
        errors,
        warnings,
        is_skipped_transfer,
    ) in parsed_intermediate:
        formatted_amount: str | None = (
            format_money(amount_dec, currency) if amount_dec is not None else None
        )

        if is_skipped_transfer:
            skipped_count += 1
            preview_rows.append(
                CsvPreviewRow(
                    row_number=row_number,
                    status=CsvPreviewRowStatus.SKIPPED,
                    selected=False,
                    transaction_type=TransactionType.TRANSFER,
                    transaction_date=tx_date,
                    amount=None,
                    description=description,
                    notes=notes,
                    raw_category=raw_category,
                    category_id=None,
                    category_name=None,
                    is_in_file_duplicate=False,
                    errors=[],
                    warnings=warnings,
                ),
            )
            continue

        is_in_file_dup: bool = False
        is_db_dup: bool = False
        if (
            tx_date is not None
            and (
                tx_type is TransactionType.INCOME or tx_type is TransactionType.EXPENSE
            )
            and formatted_amount is not None
            and description is not None
        ):
            fp: DuplicateFingerprint = (
                tx_date,
                tx_type,
                formatted_amount,
                normalize_description_for_dedup(description),
            )
            if fp in seen_in_file:
                is_in_file_dup = True
                in_file_duplicate_count += 1
                warnings.append("Identical row appears earlier in this CSV file.")
            else:
                seen_in_file.add(fp)
            if fp in existing_fingerprints:
                is_db_dup = True
                warnings.append(
                    "Matches an existing transaction in the selected account.",
                )

        status: CsvPreviewRowStatus
        selected: bool
        if errors:
            status = CsvPreviewRowStatus.ERROR
            selected = False
            error_count += 1
        elif is_db_dup:
            status = CsvPreviewRowStatus.DUPLICATE
            selected = False
            duplicate_count += 1
        else:
            status = CsvPreviewRowStatus.READY
            selected = True
            ready_count += 1

        preview_rows.append(
            CsvPreviewRow(
                row_number=row_number,
                status=status,
                selected=selected,
                transaction_type=tx_type,
                transaction_date=tx_date,
                amount=formatted_amount,
                description=description,
                notes=notes,
                raw_category=raw_category,
                category_id=(
                    resolved_category.id if resolved_category is not None else None
                ),
                category_name=(
                    resolved_category.name if resolved_category is not None else None
                ),
                is_in_file_duplicate=is_in_file_dup,
                errors=errors,
                warnings=warnings,
            ),
        )

    return CsvPreviewResponse(
        filename=filename,
        detected_delimiter=delimiter,
        detected_date_format=resolved_date_format,
        decimal_separator=options.decimal_separator,
        headers=headers,
        sample_rows=sample_rows,
        suggested_mapping=suggested_mapping,
        applied_mapping=applied_mapping,
        account_id=target_account.id if target_account is not None else None,
        currency=currency,
        summary=CsvPreviewSummary(
            total_rows=len(preview_rows),
            ready_count=ready_count,
            duplicate_count=duplicate_count,
            skipped_count=skipped_count,
            error_count=error_count,
            in_file_duplicate_count=in_file_duplicate_count,
        ),
        rows=preview_rows,
    )


def commit_csv_import(
    db: Session,
    *,
    user: User,
    payload: CsvCommitRequest,
) -> CsvCommitResponse:
    _require_onboarded_currency(user)
    target_account: Account = _get_active_target_account(
        db,
        user_id=user.id,
        account_id=payload.account_id,
    )
    currency: str = target_account.currency

    dates: list[date] = [row.transaction_date for row in payload.rows]
    existing_fingerprints: set[DuplicateFingerprint] = (
        _load_existing_fingerprints(
            db,
            user_id=user.id,
            account_id=target_account.id,
            currency=currency,
            min_date=min(dates),
            max_date=max(dates),
        )
        if payload.skip_duplicates
        else set()
    )

    staged_entry_ids: list[uuid.UUID] = []
    skipped_duplicate_count: int = 0

    try:
        for row in payload.rows:
            try:
                quantized_amount: Decimal = validate_money_precision(
                    row.amount,
                    currency,
                )
            except ValueError as exc:
                raise AppError(
                    status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
                    code="validation_error",
                    message=f"Row {row.row_number}: {exc}",
                    details=[
                        ValidationErrorItem(
                            field=f"rows.{row.row_number}.amount",
                            message=str(exc),
                            type="value_error",
                        ),
                    ],
                ) from exc

            if payload.skip_duplicates:
                fp: DuplicateFingerprint = (
                    row.transaction_date,
                    row.transaction_type,
                    format_money(quantized_amount, currency),
                    normalize_description_for_dedup(row.description),
                )
                if fp in existing_fingerprints:
                    skipped_duplicate_count += 1
                    continue

            tx_payload: TransactionPayload = TransactionPayload(
                transaction_type=row.transaction_type,
                transaction_date=row.transaction_date,
                amount=quantized_amount,
                description=row.description,
                notes=row.notes,
                account_id=target_account.id,
                category_id=row.category_id,
            )
            try:
                entry: JournalEntry = stage_manual_transaction(
                    db,
                    user=user,
                    payload=tx_payload,
                )
            except AppError as exc:
                raise AppError(
                    status_code=exc.status_code,
                    code=exc.code,
                    message=f"Row {row.row_number}: {exc.message}",
                    details=exc.details,
                ) from exc

            staged_entry_ids.append(entry.id)

        db.commit()
    except Exception:
        db.rollback()
        raise

    transactions: list[TransactionResponse] = [
        load_transaction_response(db, user_id=user.id, entry_id=eid)
        for eid in staged_entry_ids
    ]
    return CsvCommitResponse(
        account_id=target_account.id,
        currency=currency,
        imported_count=len(transactions),
        skipped_duplicate_count=skipped_duplicate_count,
        transactions=transactions,
    )
