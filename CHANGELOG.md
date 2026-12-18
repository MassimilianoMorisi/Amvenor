# Changelog

All notable changes to **AMVENOR** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] - 2026-12-18

### Added
- **Brand Identity & App Icons:**
  - Added theme-aware transparent light/dark Amvenor brand logos (`frontend/public/images/amvenor-logo*.png`, `amvenor-mark*.png`, and `docs/assets/amvenor-logo*.png`) and automatic Next.js App Router icons (`frontend/src/app/icon.png`, `apple-icon.png`).
  - Added reusable `BrandLogo` component (`frontend/src/components/layout/brand-logo.tsx`) integrated across the desktop sidebar, mobile header, unauthenticated overview landing, `/login`, `/register`, and `/onboarding`.
- **Documentation & Presentation Milestone:**
  - Added deduplicated 60-question technical architecture Q&A reference (`docs/QAs.md`).
  - Added transparent Generative AI usage and authorship declaration (`AI_USAGE.md`).
  - Added final 15-slide project presentation deck (`docs/Amvenor_Presentation.pdf`).

### Changed
- Refreshed `README.md` with an adaptive light/dark brand header, architecture rationale table, verified local setup commands, and updated cross-links.
- Aligned `docs/blueprint.md` to mark Phase 10 (CSV Import & Receipt Attachments) as delivered.
- Set explicit FastAPI OpenAPI metadata version to `1.0.0` in `backend/app/main.py` and bumped package manifests (`backend/pyproject.toml`, `frontend/package.json`) to `1.0.0`.

## [0.3.0] - 2026-12-16

### Added
- **CSV Import (Phase 10.1):**
  - Added stateless, CSRF-protected two-step CSV import endpoints (`POST /api/v1/imports/csv/preview` and `POST /api/v1/imports/csv/commit`) using `python-multipart` with a 2 MiB file-size cap, 1,000-row limit, and UTF-8/BOM decoding.
  - Added delimiter and date-format auto-detection, exact `Decimal` parsing with dot (`.`) as default decimal separator and optional comma (`,`) support, and three amount layouts (`signed`, `debit_credit`, and `type_column` for native AMVENOR CSV round-trips).
  - Added ledger and in-file duplicate detection, category matching with optional fallback categories, and atomic batch posting through `stage_manual_transaction`.
  - Added CSRF-aware `apiPostForm` upload helper and `/import` workspace with column mapping, raw sample inspection, inline category overrides, status filtering, and atomic commit.
- **Receipt & File Attachments (Phase 10.2 / ADR-0008):**
  - Authored `ADR-0008` and added `transaction_attachments` table (Alembic migration `3d15e3707eb3`), `AttachmentStorage` protocol, and `LocalFilesystemStorage` with server-generated opaque keys (`{user_id}/{attachment_id}`) and path-traversal guards (`ATTACHMENTS_STORAGE_DIR`).
  - Added `/api/v1/transactions/{transaction_id}/attachments` endpoints for listing, uploading, deleting, and private authenticated `/content` streaming with `Cache-Control: private, no-store`, `X-Content-Type-Options: nosniff`, and `Content-Security-Policy: default-src 'none'; sandbox`.
  - Enforced strict magic-byte validation (`image/jpeg`, `image/png`, `image/webp`, `application/pdf`), 5 MiB per-file limit, and a 5-attachment cap per transaction.
  - Automatically re-links attachments onto superseding entries during reversal-based transaction edits (`PUT /api/v1/transactions/{id}`), cleans up metadata and blobs on logical transaction deletion (`DELETE`), and preserves GDPR user-deletion cascades.
  - Added expandable **Receipts** drawer on `/transactions` with upload, inline image preview modal, PDF viewing, download, and removal.

### Changed
- Bumped full JSON data export (`GET /api/v1/export/data.json`) from `schema_version` `1.4` to `1.5`, adding transaction attachment metadata (`attachments`) without embedding raw binaries.
- Reorganized post-MVP roadmap numbering across `docs/blueprint.md`, `ADR-0001`, and `ADR-0005` (Phase 10: Data Ingestion & File Attachments; Phase 11: Multi-Currency, Credit Cards & Wealth; Phase 12: Open Banking, Shared Finances, Billing & AI).
- Expanded backend unit and PostgreSQL integration test suites to cover CSV import and receipt attachment lifecycles.
- Updated desktop sidebar footer label to `Personal Financial OS`.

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
