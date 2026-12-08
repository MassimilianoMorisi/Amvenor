# ADR-0005: Minimal Double-Entry Ledger, Precision Rules & Immutability

- **Status:** Accepted
- **Date:** 2026-12-08

## Decision

### 1. Minimal Four-Table Schema

Implement the core financial engine using four user-scoped tables in PostgreSQL while keeping double-entry mechanics hidden behind a simple UI:

- **`accounts`**: Stores both user-visible money accounts (`cash`, `bank`, `credit_card`; `is_system = false`) and hidden internal counter-accounts (`equity`, `income`, `expense`; `is_system = true`). Every account stores its ISO 4217 `currency` code (`ADR-0001`). System accounts are provisioned lazily per `(user_id, currency)` on the first financial write and are excluded from user-facing account lists.
- **`categories`**: User-scoped classification metadata (`income` or `expense`) with optional single-level nesting via `parent_id` (maximum depth of two: `Category` -> optional `Subcategory`, where a child must share the parent's `user_id` and `kind`, and the parent must have `parent_id IS NULL`). Default categories are seeded per user; categories referenced by ledger entries cannot be hard-deleted and are retired via `is_archived = true`.
- **`journal_entries`**: Immutable financial event header storing `user_id`, `entry_type` (`opening_balance`, `income`, `expense`, `transfer`, `reversal`), `transaction_date` (`DATE`), optional `category_id` (required for `income`/`expense` and copied onto their reversals; `NULL` for `opening_balance`/`transfer`), `description`, `notes`, `created_at`, and optional audit links `reverses_entry_id` (unique when non-null) and `supersedes_entry_id`.
- **`journal_lines`**: Immutable postings linked to `journal_entries` and `accounts`, storing `account_id`, `currency`, and signed `amount` (`NUMERIC(19, 4)`, `CHECK (amount <> 0)`).

### 2. Sign Convention & Zero-Sum Invariant

Adopt a single signed `amount` column following standard accounting sign semantics (**Debit = positive `+`**, **Credit = negative `-`**):

- **Zero-sum rule:** Every `journal_entry` must contain at least two `journal_lines` (exactly two in MVP), all referencing accounts owned by the same `user_id`, with each line's `currency` matching its account's `currency`, and `SUM(amount) = 0` per currency.
- **Posting patterns:**
  - *Opening balance:* Money account `+X` (or `-X` for existing debt), system `equity` account `-X` (or `+X`).
  - *Income (`+X`):* Money account `+X`, system `income` account `-X`.
  - *Expense (`+X`):* Money account `-X`, system `expense` account `+X`.
  - *Transfer (`+X`, including credit card payments):* Source money account `-X`, destination money account `+X`.
- **Derived balances & reporting:** Every money account balance is `COALESCE(SUM(journal_lines.amount), 0)` (positive cash/bank balance = available funds; negative credit card balance = amount owed). Monthly income and expense totals derive strictly from postings against the system `income` and `expense` accounts, automatically excluding opening balances and transfers (`ADR-0001`).

For MVP, zero-sum balance validation is enforced atomically in a single centralized backend ledger service within PostgreSQL transactions, backed by database `CHECK`, `FOREIGN KEY`, and `UNIQUE` constraints.

### 3. Immutability, Reversals & GDPR Erasure Boundary

- **Daily operations (append-only):** Posted financial rows in `journal_entries` and `journal_lines` are never mutated or deleted in place.
  - *Logical deletion:* Posts a `reversal` entry with `reverses_entry_id = original.id`, negated line amounts, the original `category_id`, and the **same `transaction_date`** as the original entry so historical monthly summaries stay accurate while `created_at` records the audit timestamp. An entry can be reversed at most once.
  - *Logical edit:* Atomically posts a `reversal` of the original entry and a new replacement entry (`supersedes_entry_id = original.id`) in a single database transaction.
- **GDPR account erasure:** Full user erasure is separated from daily accounting operations and executes an explicit hard-delete of the `users` record that cascades across `user_sessions`, `journal_lines`, `journal_entries`, `categories`, and `accounts`.

### 4. Monetary Precision, Rounding & Base-Currency Lock

- Store monetary values as `NUMERIC(19, 4)` in PostgreSQL, process exclusively with Python `decimal.Decimal`, and serialize as fixed-scale decimal strings in JSON APIs (zero floating-point arithmetic).
- Enforce currency minor-unit precision at API validation (`0` decimal places for `JPY` and `KRW`; `2` decimal places for all other supported ISO 4217 currencies). Reject over-precision user inputs with `422 validation_error` rather than silently rounding. Use `ROUND_HALF_EVEN` when future derived calculations require rounding.
- `has_financial_records(db, user_id)` returns `True` once the user owns at least one non-system account (`is_system = false`) or any `journal_entry`. Seeded default categories alone do not lock `base_currency`.

## Rationale

Modeling hidden system accounts inside `accounts` yields genuine double-entry accounting without exposing accounting jargon in the UI or introducing nullable counter-account columns. Keying system accounts by `(user_id, account_type, currency)` and storing `NUMERIC(19, 4)` keeps the schema ready for Phase 10 multi-currency support without a breaking migration. Reversal-based edits and deletions preserve full auditability and let SQL `SUM()` queries compute exact balances and monthly summaries without special-case arithmetic, while separating GDPR hard-delete avoids conflict between ledger immutability and data erasure rights.

## Deferred

Database-level deferrable balance triggers (`CONSTRAINT TRIGGER`), multi-line split transactions, cross-currency journal entries and FX gain/loss accounts, account reconciliation/closing periods, and automated credit card statement billing cycles.
