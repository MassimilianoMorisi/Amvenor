<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./docs/assets/amvenor-logo-dark.png" />
  <source media="(prefers-color-scheme: light)" srcset="./docs/assets/amvenor-logo.png" />
  <img src="./docs/assets/amvenor-logo.png" alt="AMVENOR — Personal Financial OS" width="240" />
</picture>

**All-in-One Personal Financial Operating System**  
*Your entire financial life, beautifully organized.*

![Release](https://img.shields.io/badge/release-v1.0.0-171717?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.14-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.165+-009688?style=flat-square&logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16.5-000000?style=flat-square&logo=next.js&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-5%20strict-3178C6?style=flat-square&logo=typescript&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-19-4169E1?style=flat-square&logo=postgresql&logoColor=white)

[Blueprint](./docs/blueprint.md) · [ADRs](./docs/adr/) · [Technical Q&A](./docs/QAs.md) · [Presentation (PDF)](./docs/Amvenor_Presentation.pdf) · [AI Usage](./AI_USAGE.md) · [Changelog](./CHANGELOG.md)

</div>

---

**Author:** Massimiliano Morisi — *Solo Developer / Full-Stack Developer*

## Objective & Problem Solved

Personal finance workflows are commonly fragmented across spreadsheets, banking portals, and receipt folders. Lightweight expense trackers typically store mutable single-entry rows and compute totals with floating-point numbers, leading to balance drift and broken audit trails, while enterprise accounting tools expose heavy debits/credits jargon that slows down daily use.

I designed and built **Amvenor** to solve this tension: deliver a clean, responsive personal financial operating system for daily use backed by an immutable **double-entry accounting ledger** hidden underneath, exact decimal arithmetic (`NUMERIC(19, 4)` / `Decimal` / `BigInt`), strict per-user data isolation (`user_id` scoping across all 12 tables and storage keys), and open data portability.

## Key Capabilities

- **Authentication & Onboarding:** Argon2id password hashing, opaque SHA-256 database-backed `HttpOnly` sessions, per-session double-submit CSRF protection ([ADR-0004](./docs/adr/0004-session-auth-and-csrf.md)), profile management, and ISO 4217 `base_currency` selection (28 currencies, including zero-decimal `JPY`/`KRW`) locked once financial records exist ([ADR-0001](./docs/adr/0001-mvp-scope-single-currency.md)).
- **Accounts & Categories:** Cash, bank, and credit card accounts with opening balances, ledger-derived balances, and safe Archive-over-Delete guards; 14 default two-level category groups seeded at registration plus custom two-level categories (`Category` -> `Subcategory`).
- **Double-Entry Transactions & Splits:** Income, expenses, transfers, and multi-category split transactions (2–50 allocations with per-split memos and live `BigInt` balance feedback) backed by an append-only ledger where edits and deletions post automatic atomic reversals ([ADR-0005](./docs/adr/0005-minimal-double-entry-ledger.md), [ADR-0006](./docs/adr/0006-split-transactions-line-categorization.md)).
- **Receipt & File Attachments:** Upload, view, download, and delete up to 5 JPEG, PNG, WebP, or PDF receipts (5 MiB max each) per transaction with magic-byte sniffing, opaque server-generated keys (`{user_id}/{attachment_id}`), sandboxed authenticated streaming (`Content-Security-Policy: default-src 'none'; sandbox`), edit carry-over, and GDPR blob erasure ([ADR-0008](./docs/adr/0008-receipt-and-file-attachments.md)).
- **CSV Statement Import:** Stateless two-step importer (`/import`) capped at 2 MiB / 1,000 rows with delimiter and date-format auto-detection, exact `Decimal` parsing, three amount layouts (`signed`, `debit_credit`, `type_column`), ledger/in-file duplicate detection, inline category overrides, and atomic batch commit.
- **Monthly Budgets:** Per-month (`YYYY-MM`) expense limits with automatic parent-category rollup across subcategories without double-counting totals, 80% warning and over-budget indicators, and one-click previous-month copy.
- **Recurring Transactions:** Daily, weekly, monthly, and yearly templates with anchored month-end/leap-year clamping and explicit CSRF-protected, idempotent PostgreSQL-backed execution (`process-due`, `post-next`, `skip-next`) requiring zero Redis or Celery workers ([ADR-0007](./docs/adr/0007-recurring-transactions-execution-model.md)).
- **Savings Goals:** Virtual savings allocations with derived totals (`SUM(contributions)`), optional linked accounts, deposit/withdrawal history, and row-locked (`FOR UPDATE`) negative-balance protection—cleanly decoupled from monthly cashflow.
- **Monthly Dashboard & Data Export:** Month-scoped KPIs excluding opening balances and transfers from cashflow, category breakdown, budgets and goals widgets, due-recurring banner, filterable 13-column RFC 4180 CSV export (formula-injection neutralized), and full JSON export (`schema_version: "1.5"`).

## Architecture & Tech Stack

Amvenor follows a **layered modular monolith** architecture ([ADR-0002](./docs/adr/0002-modular-monolith-repository.md)) with a strict **thin-frontend, same-origin `/api` boundary** ([ADR-0003](./docs/adr/0003-thin-frontend-same-origin-api.md)): FastAPI owns 100% of business logic, validation, and database access, while Next.js communicates exclusively over relative `/api/v1/*` paths (rewritten via [frontend/next.config.ts](./frontend/next.config.ts) in development and a reverse proxy in production), eliminating CORS overhead.

| Layer | Technologies | Engineering Rationale |
| :--- | :--- | :--- |
| **Backend API** | Python 3.14 (`uv`), FastAPI, Uvicorn, Pydantic v2, Argon2id | Strict request/response contracts (`extra="forbid"`), native dependency injection (`Depends`), and automatic OpenAPI 3.1 docs (disabled in production). |
| **Data & Migrations** | PostgreSQL 19 (Docker Compose), SQLAlchemy 2.x (sync), `psycopg` v3, Alembic | Exact `NUMERIC(19, 4)`, `CHECK` regexes, `FOR UPDATE` locking, and `DEFERRABLE INITIALLY DEFERRED` foreign keys balancing ledger immutability with GDPR user erasure. |
| **Frontend UI** | Next.js 16.5 (App Router, Turbopack), React 19.3, TypeScript 5 (`strict`), Tailwind CSS 4 | Interactive stateful workspaces (live `BigInt` split editor, 3-step CSV mapper, receipt modal), strict compile-time contract sync across 12+ API clients, and class-based Light/Dark mode. |
| **Quality & Testing** | Ruff, `mypy --strict`, pytest, `httpx2`, ESLint 10, Prettier | 21 backend unit & real PostgreSQL integration test modules against isolated `POSTGRES_TEST_DB`, plus full lint/typecheck/build gates. |

<details>
<summary><strong>Repository Structure & Architecture Decision Records (ADR-0001 to ADR-0008)</strong></summary>

```text
amvenor/
├── AI_USAGE.md             # Generative AI usage & authorship declaration
├── CHANGELOG.md            # Release history (Keep a Changelog / SemVer)
├── README.md               # Project overview, architecture & setup guide
├── compose.yaml            # Local PostgreSQL 19 Docker Compose service
├── .env.example            # Environment variable template
├── backend/
│   ├── alembic/            # Dynamic Settings-backed Alembic runner & 7 migrations
│   ├── app/
│   │   ├── api/v1/         # 13 versioned REST routers + deps.py (Auth, CSRF, DB)
│   │   ├── core/           # Config, dates, uniform errors, logging, money, security
│   │   ├── db/             # SQLAlchemy Base (naming convention) & session factory
│   │   ├── models/         # 9 ORM model files defining all 12 PostgreSQL tables
│   │   ├── schemas/        # 12 Pydantic v2 request/response schema modules
│   │   └── services/       # 15 domain services + centralized ledger & AttachmentStorage
│   ├── tests/              # 21 unit & PostgreSQL integration test modules
│   ├── pyproject.toml      # Dependencies & Ruff/mypy/pytest configurations
│   └── uv.lock             # Locked Python dependency tree
├── frontend/
│   ├── public/images/      # Light & dark Amvenor brand logo/mark assets
│   ├── src/
│   │   ├── app/            # 13 App Router pages, layout, globals.css & app icons
│   │   ├── components/     # Auth provider/guards, AppShell, BrandLogo, Dashboard, UI primitives
│   │   └── lib/            # Same-origin CSRF-aware API clients, currencies & BigInt money helpers
│   ├── next.config.ts      # Turbopack config & development /api/* rewrite proxy
│   ├── package.json        # Dependencies & lint/typecheck/format/build scripts
│   └── tsconfig.json       # Strict TypeScript compiler configuration
└── docs/
    ├── blueprint.md        # Product scope, architecture & technical risk matrix
    ├── QAs.md              # 60-question technical architecture & Q&A reference
    ├── Amvenor_Presentation.pdf  # Project presentation slide deck (PDF)
    ├── assets/             # Brand logos (light & dark)
    └── adr/
        ├── 0001-mvp-scope-single-currency.md
        ├── 0002-modular-monolith-repository.md
        ├── 0003-thin-frontend-same-origin-api.md
        ├── 0004-session-auth-and-csrf.md
        ├── 0005-minimal-double-entry-ledger.md
        ├── 0006-split-transactions-line-categorization.md
        ├── 0007-recurring-transactions-execution-model.md
        └── 0008-receipt-and-file-attachments.md
```

</details>

## Installation & Startup Instructions

### Prerequisites

- **Git** (configured with SSH authentication)
- **Docker & Docker Compose** (Linux Docker Engine, or Windows WSL 2 Ubuntu + Docker Desktop with WSL integration)
- **Python 3.14** managed via [`uv`](https://docs.astral.sh/uv/)
- **Node.js 26 LTS** & `npm`

> **Windows (WSL 2) note:** Clone and run all commands inside the WSL 2 Linux filesystem (e.g. `~/projects/amvenor`), never under `/mnt/c/`.

### Quick Start

1. **Clone the repository and configure environment variables:**
   ```bash
   git clone git@github.com:MassimilianoMorisi/Amvenor.git
   cd Amvenor
   cp .env.example .env
   ```
   Edit `.env` and set a local `POSTGRES_PASSWORD` (avoid unquoted `$` characters so Docker Compose and Python parse it identically).

2. **Start PostgreSQL 19 and create the isolated test database (once):**
   ```bash
   docker compose up -d
   docker compose ps
   docker compose exec db sh -c 'psql -U "$POSTGRES_USER" -d postgres -c "CREATE DATABASE amvenor_test;"'
   ```
   Wait until `db` reports `(healthy)`. Use `docker compose down` to stop without losing data (`docker compose down -v` wipes the volume).

3. **Install backend dependencies, run migrations, and start the FastAPI server:**
   ```bash
   cd backend
   uv sync
   uv run alembic upgrade head
   uv run uvicorn app.main:app --reload
   ```
   Verify readiness at `http://127.0.0.1:8000/api/v1/health` and `http://127.0.0.1:8000/api/v1/health/ready`. Interactive Swagger UI (`/docs`) and ReDoc (`/redoc`) are enabled automatically in non-production environments.

4. **Install frontend dependencies and start the Next.js development server:**
   In a second terminal from the repository root:
   ```bash
   cd frontend
   npm install
   npm run dev
   ```
   Open `http://localhost:3000`. All browser requests to `/api/*` are forwarded transparently to `API_BACKEND_URL` (default `http://127.0.0.1:8000`) via Next.js rewrites.

## Quality Checks & Database Migrations

```bash
# Database migrations (run from backend/)
uv run alembic current
uv run alembic upgrade head
uv run alembic check

# Backend quality gates (run from backend/)
uv run ruff check .
uv run ruff format --check .
uv run mypy app tests alembic/env.py
uv run pytest

# Frontend quality gates (run from frontend/)
npm run lint
npm run typecheck
npm run format:check
npm run build
```

To run backend test groups selectively: `uv run pytest -m "not integration"` (fast unit tests) or `uv run pytest -m integration` (PostgreSQL integration tests against `POSTGRES_TEST_DB`).

## AI Usage Declaration

Generative AI tools (primarily **Gemini**, with brief early-stage brainstorming/design assistance from ChatGPT and Claude) were used as a development and documentation aid during the creation of Amvenor—supporting boilerplate acceleration, debugging, test scaffolding, and technical writing.

The project vision, requirements, architectural decisions, coding standards, security verification, and final validation remain the sole responsibility and authorship of **Massimiliano Morisi**. For the complete, transparent disclosure, see [AI_USAGE.md](./AI_USAGE.md).

## Git Workflow

- **`main`** holds stable releases only; never commit directly to it.
- **`develop`** is the active integration branch.
- Feature, fix, refactor, documentation, and release work occurs on short-lived branches (`feature/*`, `fix/*`, `refactor/*`, `docs/*`, `release/*`) merged with `--no-ff`.
- All commits follow [Conventional Commits](https://www.conventionalcommits.org/) in English (`<type>(<scope>): <description>`).
