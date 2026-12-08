# AMVENOR — Project Blueprint

## 1. Product Overview & Vision

**AMVENOR** is a modern personal financial platform designed as an **All-in-One Financial Operating System** (*"Your entire financial life, beautifully organized"*).

It starts as a focused, reliable tool for personal daily use and is architected from day one to grow into a multi-user SaaS without rewriting its core data model, security boundaries, or financial engine.

**Core brand values:** Trust, clarity, control, stability, and measurable financial growth.

---

## 2. MVP Scope (Phases 0–8)

### In Scope
- **Accounts & Profile:** User registration, login, logout, basic profile, and base currency selection at onboarding.
- **Money Accounts:** Cash, bank, and credit card accounts with opening balances.
- **Transactions:** Manual recording, editing, and deletion of income, expenses, and account-to-account transfers (including credit card payments).
- **Categories:** Pre-populated default categories per user plus user-created categories, structured up to two levels (`Category` → optional `Subcategory`), single category per transaction.
- **Balances & Dashboard:** Account balances derived from the ledger, plus a monthly income vs. expense summary. Opening balances and transfers are excluded from income/expense totals.
- **Data Export:** CSV export for transactions and structured JSON export for full user data.
- **UI & Accessibility:** Responsive web app (desktop and mobile), light and dark themes, English UI (structured for future localization), and complete UI states (loading, empty, error, validation, onboarding).

### Primary User Journey
1. Sign up and select a single base currency (e.g., `EUR`).
2. Create initial accounts (cash, bank, credit card) with opening balances.
3. Record daily income, expenses, and transfers (using default or custom categories).
4. Review real-time account balances and the monthly summary on the dashboard.
5. Export transactions (CSV) or full account data (JSON) at any time.

### Explicit Non-Goals (Post-MVP)
- Multi-currency accounts, exchange rates, and cross-currency transfers (Phase 10).
- Credit card statements, credit limits, and billing-cycle automation.
- Split transactions, receipt/file attachments, CSV import, budgets, recurring transactions, and savings goals (Phase 9).
- Investments, portfolios, net worth history, bank sync, shared finances, billing/subscriptions, and AI features (Phases 10–11).

---

## 3. Core Architecture & Conventions

- **Architecture:** Modular monolith inside a single Git repository:
  - `backend/` — Python, FastAPI, SQLAlchemy 2.x, Pydantic, Alembic (introduced in Phases 3–4).
  - `frontend/` — Next.js, React, TypeScript, Tailwind CSS; additional libraries added strictly when a feature requires them (introduced in Phase 5).
  - `docs/` — Blueprint and Architecture Decision Records (`docs/adr/`).
- **Database:** PostgreSQL, managed via Docker Compose in development for Windows (WSL 2) and Linux parity.
- **Frontend–Backend Boundary:** FastAPI is the sole source of business logic and data. Next.js stays thin and communicates with the backend via same-origin `/api` requests. Authentication uses `HttpOnly` cookies with CSRF protection. Private MVP data is fetched client-side.
- **Financial Integrity Rules:**
  - `Decimal` in Python, `NUMERIC` in PostgreSQL, strings in JSON/UI; zero floating-point arithmetic for money.
  - Every account and ledger entry stores its currency code.
  - Minimal, immutable double-entry ledger hidden behind a simple UI (schema, precision, and immutability rules defined in `ADR-0005`).
  - Strict per-user data isolation enforced and tested on every endpoint.
- **Git & Quality Conventions:**
  - Permanent branches: `main` (stable releases) and `develop` (integration). Work happens on short-lived branches (`feature/*`, `fix/*`, `refactor/*`, `docs/*`).
  - Conventional Commits in English (`<type>(<scope>): <description>`).
  - Code, identifiers, UI text, and documentation in English.
  - Automated tests running against PostgreSQL from Phase 3 onward.

---

## 4. Key Technical Risks & Mitigations

| Risk | Mitigation |
| --- | --- |
| **Over-engineering the double-entry ledger** | Keep the ledger strictly minimal (only accounts, journal entries, and lines needed for core flows); finalize schema in Phase 7 before coding. |
| **Immutability vs. GDPR data deletion** | Separate daily logical deletion (ledger reversal) from account erasure (explicit hard-delete cascade / retention policy). |
| **Learning curve across new tools** | Introduce one new technology at a time (backend foundations first, frontend second) and add libraries only when needed. |
| **Same-origin `/api` proxy differences in production** | Keep frontend API calls agnostic (always `/api/...`) so Next.js rewrites handle dev and a reverse proxy handles production cleanly. |
| **Windows vs. Linux environment drift** | Develop inside WSL 2 on Windows, use Docker Compose for PostgreSQL, and enforce line endings via `.gitattributes`. |

---

## 5. Architecture Decision Records

Key architectural decisions are tracked individually in [`docs/adr/`](./adr/):

- [ADR-0001: MVP Scope & Single-Currency Constraint](./adr/0001-mvp-scope-single-currency.md)
- [ADR-0002: Modular Monolith in a Single Repository](./adr/0002-modular-monolith-repository.md)
- [ADR-0003: Thin Frontend & Same-Origin `/api` Boundary](./adr/0003-thin-frontend-same-origin-api.md)
- [ADR-0004: Database-Backed Sessions, Argon2id Passwords & CSRF Protection](./adr/0004-session-auth-and-csrf.md)
- [ADR-0005: Minimal Double-Entry Ledger, Precision Rules & Immutability](./adr/0005-minimal-double-entry-ledger.md)
