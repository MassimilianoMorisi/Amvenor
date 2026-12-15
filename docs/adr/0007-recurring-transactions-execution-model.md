# ADR-0007: Recurring Transactions & Idempotent PostgreSQL-Backed Execution

- **Status:** Accepted
- **Date:** 2026-12-12

## Decision

Implement recurring transactions using two user-scoped PostgreSQL tables (`recurring_rules` and `recurring_occurrences`) with explicit, idempotent, user-triggered materialization endpoints rather than background worker queues or side-effecting `GET` requests.

### 1. Schema Design

- **`recurring_rules`:** Stores reusable templates for `income`, `expense` (single-category), and `transfer` transactions:
  - Financial fields: `transaction_type`, `amount` (`NUMERIC(19, 4)`, `CHECK (amount > 0)`), `currency` (ISO 4217), `description`, optional `notes`, `account_id`, optional `destination_account_id`, and optional `category_id` (matching the transaction type rules of `ADR-0005`).
  - Schedule fields: `frequency` (`daily`, `weekly`, `monthly`, `yearly`), `interval` (`SMALLINT`, `1..365`, default `1`), `start_date` (`DATE`), optional `end_date` (`DATE`, `CHECK (end_date IS NULL OR end_date >= start_date)`), nullable `next_run_date` (`DATE`, `NULL` once completed past `end_date`), and `is_active` (`BOOLEAN`, pause/resume).
  - Intra-user references (`account_id`, `destination_account_id`, `category_id`) use `DEFERRABLE INITIALLY DEFERRED` foreign keys so active rules block accidental hard-deletion of referenced accounts/categories while GDPR user erasure cascades cleanly (`ADR-0005`).
- **`recurring_occurrences`:** Audit and idempotency log linking a `rule_id` (`ON DELETE CASCADE`) to each materialized `scheduled_date` with `status` (`posted` or `skipped`) and optional `journal_entry_id` (`DEFERRABLE INITIALLY DEFERRED`, required when `posted`, `NULL` when `skipped`).
  - A `UNIQUE (rule_id, scheduled_date)` constraint guarantees at the database level that an occurrence can never be posted or skipped twice.

### 2. Date Calculation & Drift Prevention

Compute subsequent `monthly` and `yearly` occurrences relative to `start_date.day` with end-of-month clamping (e.g., a monthly rule starting on `2026-01-31` produces `2026-02-28`, `2026-03-31`, `2026-04-30`, `2026-05-31`) so schedules never permanently drift to shorter month lengths.

### 3. Explicit Idempotent Execution (No Redis / No Celery)

- **No side effects on `GET`:** Reading `/api/v1/recurring` or `/api/v1/dashboard/summary` never mutates the ledger. Instead, read endpoints report `due_count` / `is_due` so the UI clearly notifies the user when scheduled items are ready.
- **Explicit CSRF-protected `POST` operations (`ADR-0004`):**
  - `POST /api/v1/recurring/process-due`: Atomically locks active due rules (`SELECT ... FOR UPDATE`), posts every due occurrence up to `as_of_date` (default today, bounded by a per-request safety cap) through the existing double-entry transaction staging service, records `recurring_occurrences(status='posted')`, and advances `next_run_date`.
  - `POST /api/v1/recurring/{rule_id}/post-next`: Materializes the rule's single `next_run_date` occurrence immediately (allowing early posting) and advances `next_run_date`.
  - `POST /api/v1/recurring/{rule_id}/skip-next`: Records `recurring_occurrences(status='skipped')` for `next_run_date` without touching the ledger and advances `next_run_date`.
- **Immutability & rule lifecycle:** Editing or deleting a `recurring_rule` only affects future occurrences; previously posted `journal_entries` remain intact and immutable (`ADR-0005`). Because `recurring_rules` represent user financial configuration denominated in `currency`, their presence locks `base_currency` (`ADR-0001`).

## Rationale

This design respects the Redis/Celery-free modular monolith (`ADR-0002`), preserves REST safety and CSRF guarantees (`ADR-0004`), and keeps every ledger write transparent and auditable. If a future SaaS tier adds scheduled background execution, a lightweight periodic runner can invoke the exact same idempotent PostgreSQL service function without schema changes or duplicate-posting risk.

## Deferred

Automated unattended background scheduling (cron/worker), split-category recurring templates, variable-amount estimates/reminders, and automatic retry notifications for archived accounts or categories.
