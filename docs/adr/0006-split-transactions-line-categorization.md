# ADR-0006: Split Transactions & Line-Level Categorization

- **Status:** Accepted
- **Date:** 2026-12-12

## Decision

Extend the minimal double-entry ledger (`ADR-0005`) to support multi-category split transactions for `income` and `expense` entries by moving category attribution from `journal_entries` to `journal_lines`.

### 1. Schema Changes

- **`journal_lines`:**
  - Add nullable `category_id` (`UUID`, indexed, `FOREIGN KEY` referencing `categories.id` with `DEFERRABLE INITIALLY DEFERRED`).
  - Add nullable `memo` (`VARCHAR(200)`, `CHECK (memo IS NULL OR length(btrim(memo)) > 0)`) for optional per-split descriptions.
  - Add non-null `line_order` (`SMALLINT`, `DEFAULT 0`, `CHECK (line_order >= 0)`) so multi-line splits preserve deterministic display order independent of UUID generation or transaction timestamps.
- **`journal_entries`:**
  - Backfill existing `journal_entries.category_id` onto each entry's system `income`/`expense` `journal_lines` row during migration.
  - Drop `journal_entries.category_id`, its foreign key, its index, and `ck_journal_entries_category_matches_entry_type`.

### 2. Double-Entry Posting & Immutability Rules

- **Scope:** Only `income` and `expense` transactions support splits. `opening_balance` and `transfer` entries remain two-line entries with `category_id = NULL` and `memo = NULL` on all lines.
- **Posting structure for `income` / `expense`:**
  - Exactly one user money-account line (`line_order = 0`, `category_id = NULL`, `memo = NULL`) carrying the total signed amount (`+total` for `income`, `-total` for `expense`).
  - One or more system counter-account lines (`line_order = 1..N`, up to 50 splits per transaction) against the user's system `income` or `expense` account, each carrying a strictly positive split magnitude (signed `-split_amount` for `income`, `+split_amount` for `expense`), a required active `category_id` matching the entry kind, and an optional `memo`.
  - The zero-sum invariant (`SUM(journal_lines.amount) = 0` per currency) and minor-unit precision rules (`ADR-0005`) remain unchanged and are validated atomically in the centralized ledger service.
  - Duplicate categories within the same split entry are permitted (e.g., separate memoed items under the same category).
- **Reversals & edits:** `reverse_journal_entry` copies `category_id`, `memo`, and `line_order` from each original line onto its negated reversal line. Edits continue to atomically post a reversal of the original entry and a replacement entry with `supersedes_entry_id = original.id`.
- **Category protection & reporting:**
  - Categories referenced by any `journal_lines.category_id` cannot be hard-deleted (`409 category_in_use`) and must be archived instead.
  - Monthly category spending breakdowns (dashboard and future budgets) aggregate `SUM(journal_lines.amount)` grouped by `journal_lines.category_id` on system `expense` accounts, automatically netting reversals per split category.

### 3. API & Export Contract

- **Transaction writes (`POST` / `PUT /api/v1/transactions`):**
  - For `income` and `expense`, callers supply either `category_id` (single-category transaction, backward-compatible with `v0.1.0`) or `splits` (an array of 2–50 `{ category_id, amount, memo? }` items whose amounts sum exactly to `amount`), mutually exclusively.
  - `transfer` payloads must omit both `category_id` and `splits`.
- **Transaction reads (`TransactionResponse`):**
  - Retains `category_id` and `category_name` (populated for single-category transactions; `null` for split transactions and transfers).
  - Adds `is_split: bool` and `splits: list[TransactionSplitResponse]` (1 item for single-category income/expense, `2..N` items for split income/expense, empty list for transfers).
  - Filtering by `category_id` returns any transaction having at least one line assigned to that category or one of its subcategories.
- **CSV export (`GET /api/v1/export/transactions.csv`):**
  - Adds `is_split` and `split_memo` columns.
  - Emits one row per split allocation for split transactions (repeating the transaction `id`, date, description, account, and notes while placing each split's amount, category, and sanitized memo on its row) so spreadsheet totals and per-category pivots remain exact. When a `category_id` filter is applied, only matching split rows are emitted.
- **JSON export (`GET /api/v1/export/data.json`):**
  - Increments `schema_version` to `"1.1"`; moves `category_id` and `category_name` (plus `memo`) onto `ExportJournalLine` and includes `is_split`/`splits` in `transactions`.

## Rationale

Storing `category_id` exclusively on system `income`/`expense` journal lines avoids dual-source drift between entry-level and line-level categories and keeps double-entry accounting mechanically sound. Reversals, category filters, dashboard breakdowns, and upcoming Phase 9.2 budgets all evaluate a single uniform SQL join path over `journal_lines`. Adding `line_order` guarantees stable split ordering without relying on UUIDs or identical transaction timestamps.

## Deferred

Multi-account split entries (e.g., paying one expense from two funding accounts simultaneously), split transfers, and percentage-based split templates.
