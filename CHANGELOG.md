# Changelog

All notable changes to **AMVENOR** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.0] - 2026-12-15

### Added
- **Split Transactions (Phase 9.1 / ADR-0006):**
  - Moved `category_id` from `journal_entries` to `journal_lines`, adding `memo` and `line_order` for multi-category income and expense splits (2–50 allocations) with exact zero-sum ledger validation and immutable reversals.
  - Added split transaction editor with live remaining-allocation feedback and split badges/breakdowns on `/transactions` and Dashboard.
  - Expanded CSV export to 13 columns emitting one row per split allocation (`is_split`, `split_memo`) with category-hierarchy filtering.
- **Monthly Budgets (Phase 9.2):**
  - Added `budgets` table and `/api/v1/budgets` CRUD plus `POST /api/v1/budgets/copy-previous`.
  - Added automatic parent-category spending rollup across subcategories without double-counting monthly summary totals, with 80% warning and over-100% over-budget thresholds.
  - Added `/budgets` workspace and **Monthly budgets** progress widget on the Dashboard.
- **Recurring Transactions (Phase 9.3 / ADR-0007):**
  - Added `recurring_rules` and `recurring_occurrences` tables with `UNIQUE (rule_id, scheduled_date)` idempotency and anchored month-end/leap-year date clamping (PostgreSQL-only, no Redis/Celery).
  - Added `/api/v1/recurring` CRUD plus explicit CSRF-protected `POST /process-due`, `POST /{rule_id}/post-next`, and `POST /{rule_id}/skip-next`.
  - Added `/recurring` workspace and interactive due-items notification banner on the Dashboard.
- **Savings Goals (Phase 9.4):**
  - Added `savings_goals` and `savings_goal_contributions` tables with derived balances (`SUM(amount)`), optional account linking, and row-locked withdrawal protection (`insufficient_goal_balance`).
  - Added `/api/v1/goals` CRUD plus contribution deposit, withdrawal, and delete endpoints.
  - Added `/goals` workspace with expandable contribution history and **Savings goals** widget on the Dashboard.

### Changed
- Bumped full JSON data export (`GET /api/v1/export/data.json`) from `schema_version` `1.0` to `1.4`, adding `budgets`, `recurring_rules`, and `savings_goals` (with nested contributions).
- Extended `base_currency` lock (`has_financial_records`) and account/category deletion guards to cover budgets, recurring rules, and savings goals while preserving cascading GDPR user erasure.
- Expanded backend test suite to 67 passing unit and PostgreSQL integration tests.

## [0.1.0] - 2026-12-10

### Added
- Initial MVP release of AMVENOR (FastAPI + PostgreSQL + SQLAlchemy/Alembic + Next.js/React/TypeScript).
- Opaque database-backed sessions with `HttpOnly` cookies, Argon2id password hashing, and double-submit CSRF protection (`ADR-0004`).
- User onboarding with ISO 4217 base currency selection and post-record lock (`ADR-0001`).
- Immutable double-entry ledger (`accounts`, `categories`, `journal_entries`, `journal_lines`) with derived balances and reversal-based edits/deletions (`ADR-0005`).
- Accounts, two-level default/custom categories, manual transactions (income, expense, transfer), monthly Dashboard summary, and CSV/JSON data export (`schema_version` `1.0`).
