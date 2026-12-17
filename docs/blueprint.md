# AMVENOR — Project Blueprint

## 1. Product Overview & Vision

**AMVENOR** is a modern personal financial platform designed as an **All-in-One Financial Operating System** (*"Your entire financial life, beautifully organized"*).

It starts as a focused, reliable tool for personal daily use and is architected from day one to grow into a multi-user SaaS without rewriting its core data model, security boundaries, or financial engine.

**Core brand values:** Trust, clarity, control, stability, and measurable financial growth.

---

## 2. Delivered MVP Scope (Phases 0–8 — Released as `v0.1.0`)

### Delivered Capabilities
- **Accounts & Profile:** User registration, login, logout, basic profile, and base currency selection at onboarding (locked once financial records exist).
- **Money Accounts:** Cash, bank, and credit card accounts with opening balances, archiving, and ledger-derived balances.
- **Transactions:** Manual recording, editing, and deletion of income, expenses, and account-to-account transfers (including credit card payments) backed by an immutable double-entry ledger.
- **Categories:** Pre-populated default categories per user plus user-created categories, structured up to two levels (`Category` → optional `Subcategory`).
- **Balances & Dashboard:** Account balances derived from the ledger, plus a monthly income vs. expense summary and category breakdown. Opening balances and transfers are excluded from income/expense totals.
- **Data Export:** Filterable RFC 4180 CSV export for transactions (with formula-injection protection) and structured JSON export for full user data.
- **UI & Accessibility:** Responsive web app (desktop and mobile), light and dark themes, English UI (structured for future localization), and complete UI states (loading, empty, error, validation, onboarding).

---

## 3. Post-MVP Roadmap

### Phase 9 — Personal Finance Depth (Delivered in `v0.2.0`)
Expanded AMVENOR's daily personal finance workflows on top of the single-currency double-entry engine (`ADR-0001`):
1. **9.1 Split Transactions (`ADR-0006`):** Allocate a single income or expense transaction across 2–50 categories with per-split amounts and optional memos, line-level categorization, exact reversals, and per-split CSV rows.
2. **9.2 Monthly Budgets:** Monthly (`YYYY-MM`) spending limits per expense category with automatic parent-category rollup across subcategories (no double-counting in monthly totals), 80% warning / over-budget status, previous-month copy, and Dashboard progress summary.
3. **9.3 Recurring Transactions (`ADR-0007`):** Daily/weekly/monthly/yearly templates for income, expenses, and transfers with anchored month-end/leap-year date clamping and explicit, idempotent PostgreSQL-backed execution (`process-due`, `post-next`, `skip-next`) plus a Dashboard due-items banner.
4. **9.4 Savings Goals:** Target amounts, optional target dates and linked accounts, derived progress from contribution deposits/withdrawals with negative-balance protection, expandable contribution history, Dashboard summary, and JSON export (`schema_version` `1.4`).

### Phase 10 — Data Ingestion & File Attachments (Delivered in `v0.3.0`)
Introduces `multipart/form-data` ingestion and binary file-handling security boundaries:
1. **10.1 CSV Import:** Upload, column mapping, preview/validation, deduplication, and atomic batch posting of bank/card statement CSV files.
2. **10.2 Receipt & File Attachments (`ADR-0008`):** Upload, secure storage, private authenticated viewing, and GDPR-compliant deletion of receipts/documents attached to transactions.

### Future Roadmap (Phases 11–12)
- **Phase 11 — Multi-Currency, Credit Cards & Wealth:** Multi-currency accounts, exchange rates, cross-currency transfers, credit card billing cycles/limits, investments/portfolios, and net worth history.
- **Phase 12 — Open Banking, Shared Finances, Billing & AI:** Bank sync (open banking), shared finances, billing/subscriptions, and AI features.

---

## 4. Core Architecture & Conventions

- **Architecture:** Modular monolith inside a single Git repository:
  - `backend/` — Python 3.14, FastAPI, SQLAlchemy 2.x, Pydantic, Alembic.
  - `frontend/` — Next.js, React, TypeScript, Tailwind CSS; additional libraries added strictly when a feature requires them.
  - `docs/` — Blueprint and Architecture Decision Records (`docs/adr/`).
- **Database:** PostgreSQL 19, managed via Docker Compose in development for Windows (WSL 2) and Linux parity.
- **Frontend–Backend Boundary:** FastAPI is the sole source of business logic and data. Next.js stays thin and communicates with the backend via same-origin `/api` requests. Authentication uses `HttpOnly` cookies with CSRF protection. Private user data is fetched client-side.
- **Financial Integrity Rules:**
  - `Decimal` in Python, `NUMERIC(19, 4)` in PostgreSQL, fixed-scale strings in JSON/UI; zero floating-point arithmetic for money.
  - Every account, ledger line, budget, recurring rule, and savings goal stores its ISO 4217 currency code; `base_currency` locks once any financial record exists (`ADR-0001`).
  - Minimal, immutable double-entry ledger hidden behind a simple UI (`ADR-0005`, `ADR-0006`), with explicit idempotent recurring materialization (`ADR-0007`).
  - Strict per-user data isolation enforced and tested on every endpoint.
- **Git & Quality Conventions:**
  - Permanent branches: `main` (stable releases) and `develop` (integration). Work happens on short-lived branches (`feature/*`, `fix/*`, `refactor/*`, `docs/*`, `release/*`) merged via `--no-ff`.
  - Conventional Commits in English (`<type>(<scope>): <description>`).
  - Code, identifiers, UI text, and documentation in English.
  - Automated unit and PostgreSQL integration tests running against an isolated test database (`POSTGRES_TEST_DB`).

---

## 5. Key Technical Risks & Mitigations

| Risk | Mitigation |
| --- | --- |
| **Over-engineering the double-entry ledger** | Keep the ledger minimal and extend it only with targeted ADRs (e.g., line-level categorization in `ADR-0006`) before building dependent modules like budgets. |
| **Immutability vs. GDPR data deletion** | Separate daily logical deletion (ledger reversal) from account erasure (explicit hard-delete cascade / storage cleanup). |
| **Recurring execution without background queues** | Implemented an explicit, idempotent PostgreSQL-backed execution model (`ADR-0007`) without introducing Redis/Celery (`ADR-0002`). |
| **File attachment security & storage coupling** | Isolated binary storage behind a narrow backend interface (`AttachmentStorage`) with strict magic-byte MIME/size checks and private sandboxed streaming (`ADR-0008`). |
| **Same-origin `/api` proxy differences in production** | Keep frontend API calls agnostic (always `/api/...`) so Next.js rewrites handle dev and a reverse proxy handles production cleanly. |
| **Windows vs. Linux environment drift** | Develop inside WSL 2 on Windows, use Docker Compose for PostgreSQL, and enforce line endings via `.gitattributes`. |

---

## 6. Architecture Decision Records

Key architectural decisions are tracked individually in [`docs/adr/`](./adr/):

- [ADR-0001: MVP Scope & Single-Currency Constraint](./adr/0001-mvp-scope-single-currency.md)
- [ADR-0002: Modular Monolith in a Single Repository](./adr/0002-modular-monolith-repository.md)
- [ADR-0003: Thin Frontend & Same-Origin `/api` Boundary](./adr/0003-thin-frontend-same-origin-api.md)
- [ADR-0004: Database-Backed Sessions, Argon2id Passwords & CSRF Protection](./adr/0004-session-auth-and-csrf.md)
- [ADR-0005: Minimal Double-Entry Ledger, Precision Rules & Immutability](./adr/0005-minimal-double-entry-ledger.md)
- [ADR-0006: Split Transactions & Line-Level Categorization](./adr/0006-split-transactions-line-categorization.md)
- [ADR-0007: Recurring Transactions & Idempotent PostgreSQL-Backed Execution](./adr/0007-recurring-transactions-execution-model.md)
- [ADR-0008: Transaction Receipt & File Attachments](./adr/0008-receipt-and-file-attachments.md)
