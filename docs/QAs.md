# Amvenor — Technical Architecture & Engineering Q&A

**Project:** Amvenor — All-in-One Personal Financial Operating System  
**Author:** Massimiliano Morisi  
**Role:** Solo Developer / Full-Stack Developer  
**Release:** `v1.0.0` (built on the verified `v0.3.0` codebase)

This technical reference documents the architectural trade-offs, domain invariants, technology choices, security boundaries, and advanced modules of Amvenor. Every answer maps directly to the source code, [docs/blueprint.md](./blueprint.md), and Architecture Decision Records ([ADR-0001](./adr/0001-mvp-scope-single-currency.md)–[ADR-0008](./adr/0008-receipt-and-file-attachments.md)).

---

## Table of Contents

- [1. Overview & Architecture](#1-overview--architecture) (`Q01`–`Q08`)
- [2. Tech Stack & Trade-offs](#2-tech-stack--trade-offs) (`Q09`–`Q12`)
- [3. Project Structure & Documentation](#3-project-structure--documentation) (`Q13`–`Q21`)
- [4. Domain, Double-Entry Ledger & Database](#4-domain-double-entry-ledger--database) (`Q22`–`Q31`)
- [5. Backend: FastAPI & Python](#5-backend-fastapi--python) (`Q32`–`Q42`)
- [6. Frontend: Next.js, React & TypeScript](#6-frontend-nextjs-react--typescript) (`Q43`–`Q48`)
- [7. Advanced Modules](#7-advanced-modules) (`Q49`–`Q52`)
- [8. Security](#8-security) (`Q53`–`Q54`)
- [9. Testing, Tooling, Releases & CI/CD](#9-testing-tooling-releases--cicd) (`Q55`–`Q60`)

---

## 1. Overview & Architecture

### Q01: Would a server-side template engine such as Jinja2 have meant less complexity and less frontend code?

**Short answer:**  
For basic CRUD pages, a server-side template engine like Jinja2 would have reduced initial setup by eliminating Node.js, React, and TypeScript. However, Amvenor contains stateful, interactive financial workflows—such as the live-balancing split transaction editor, the 3-step CSV import mapper, and inline receipt preview modals—that quickly become brittle in plain server-rendered HTML. Separating the FastAPI JSON API from a Next.js/React frontend also keeps the backend completely portable for future mobile or CLI clients.

**Trade-off comparison:**

| Aspect | Jinja2 (Server-Side Templates) | FastAPI JSON API + Next.js/React (Amvenor) |
| :--- | :--- | :--- |
| **Initial Setup** | Simpler (Python-only runtime) | Higher upfront setup (Python + Node.js/TypeScript) |
| **Interactive Workflows** | Full reloads or ad-hoc JS/HTMX | Native React state (`useState`, `useMemo`) |
| **Backend Portability** | Coupled to HTML views | Pure JSON API reusable by mobile or CLI clients |
| **Contract Safety** | Unchecked template variables | Pydantic v2 schemas paired with strict TypeScript |

**In Amvenor:**
- The backend ([backend/app/main.py](../backend/app/main.py) and `backend/app/api/v1/*`) returns only JSON (plus CSV/binary downloads in `export.py` and `attachments.py`), with zero HTML templates.
- Stateful workflows include live `BigInt` split-allocation balancing (`splitAllocationSummary`) and the receipt preview modal (`previewModal`) in [frontend/src/app/transactions/page.tsx](../frontend/src/app/transactions/page.tsx), plus multi-step CSV mapping and inline category overrides in [frontend/src/app/import/page.tsx](../frontend/src/app/import/page.tsx).

**Rationale:**  
Per [ADR-0003](./adr/0003-thin-frontend-same-origin-api.md), keeping FastAPI as a pure API server and Next.js as a thin client enforces clear separation of concerns and compile-time contract checks (`tsc --noEmit`) across [frontend/src/lib/api/types.ts](../frontend/src/lib/api/types.ts).

**Follow-up:**  
*Q: "Couldn't you have used Jinja2 + HTMX to avoid React?"*  
*A: "HTMX is a lightweight alternative for server-driven fragments. I chose Next.js, React, and strict TypeScript to maintain an explicit JSON API boundary, run client-side `BigInt` precision checks on split edits, and keep the backend reusable for non-browser clients."*

---

### Q02: Is Next.js the middleware?

**Short answer:**  
No. Next.js is my **frontend web framework**, not middleware. In local development, Next.js forwards `/api/*` requests to FastAPI via rewrites so the browser stays on one origin without CORS, while in production a dedicated reverse proxy (such as Nginx or Caddy) performs that forwarding.

**In Amvenor:**
- Next.js offers an optional `middleware.ts` feature, which **I deliberately did not use**—there is no `middleware.ts` in `frontend/`.
- [frontend/next.config.ts](../frontend/next.config.ts) defines `rewrites()` forwarding `/api/:path*` to `API_BACKEND_URL` (default `http://127.0.0.1:8000`) only in non-production environments (or when `API_BACKEND_URL` is explicitly set).
- Real request interception—session auth, CSRF verification, and uniform error handling—runs inside FastAPI dependencies ([backend/app/api/deps.py](../backend/app/api/deps.py): `get_current_auth`, `require_csrf`) and exception handlers ([backend/app/core/errors.py](../backend/app/core/errors.py)).

**Rationale:**  
Per [ADR-0003](./adr/0003-thin-frontend-same-origin-api.md), keeping security checks exclusively in FastAPI avoids duplicating authorization logic across Node.js and Python.

**Follow-up:**  
*Q: "Why not use Next.js `middleware.ts` to protect routes like `/accounts`?"*  
*A: "Session tokens are opaque SHA-256 hashes stored in PostgreSQL (`ADR-0004`), and Next.js never connects directly to PostgreSQL (`ADR-0003`). FastAPI enforces authorization on every API request, while `RequireOnboardedUser` handles client-side route redirects."*

---

### Q03: What is Next.js? Is Amvenor an SPA, an MPA, or a hybrid—and what are all the frontend routes?

**Short answer:**  
Next.js is a React framework providing file-system routing, bundling (Turbopack), and server-side rendering. Having multiple URLs (`/accounts`, `/transactions`, `/budgets`) does not disqualify SPA behavior, because client-side routers swap views without reloading the page. Using the **Next.js App Router**, Amvenor is a **hybrid application**: Next.js serves pre-rendered initial HTML on the first request and then hydrates React in the browser for instant, no-reload SPA-like navigation.

**Comparison:**

| Feature | Pure SPA (Vite + React Router) | Traditional MPA (Jinja2 / PHP) | Next.js App Router (Hybrid — Amvenor) |
| :--- | :--- | :--- | :--- |
| **First Page Load** | Empty HTML shell; JS builds DOM | Complete HTML from server | Pre-rendered HTML + React hydration |
| **Route Transitions** | Instant JS DOM swap (no reload) | Full browser reload per click | Instant JS DOM swap via `<Link>` |
| **Routing** | External client router | Server route definitions | Built-in file-system routing (`src/app/*/page.tsx`) |

**All 13 routes under `frontend/src/app/`:**
- `/` — [frontend/src/app/page.tsx](../frontend/src/app/page.tsx): Monthly Dashboard (`OverviewWorkspace`)
- `/login`, `/register`, `/onboarding`, `/profile` — Authentication, base-currency onboarding, and profile management
- `/accounts`, `/categories`, `/transactions` — Core double-entry financial workspaces (accounts, two-level categories, splits, and receipts)
- `/recurring`, `/budgets`, `/goals` — Recurring schedules, monthly expense budgets, and virtual savings goals
- `/import`, `/export` — 3-step CSV statement importer and CSV/JSON data export

Navigation items live in [frontend/src/components/layout/app-shell.tsx](../frontend/src/components/layout/app-shell.tsx) (`getNavItems`), while [frontend/src/app/layout.tsx](../frontend/src/app/layout.tsx) runs as a Server Component injecting `THEME_INIT_SCRIPT` before first paint to prevent light/dark flash (FOUC).

**Follow-up:**  
*Q: "What is hydration?"*  
*A: "Hydration is the phase where React loads in the browser and attaches event listeners and state to the static HTML already rendered by Next.js."*

---

### Q04: How do the database, backend, proxy, and frontend communicate—and which changes alter system internals?

**Short answer:**  
The browser speaks only to one origin over HTTP(S). Page routes go to Next.js, while `/api/v1/*` requests are forwarded—by Next.js rewrites in dev or a reverse proxy in production—to FastAPI. FastAPI validates requests, checks session cookies and CSRF headers, runs domain services, and communicates with PostgreSQL 19 over TCP via SQLAlchemy 2.x and `psycopg` v3 (plus local disk via `AttachmentStorage` for receipt binaries).

**Request Flow:**

```mermaid
sequenceDiagram
    participant Browser as Browser (React UI)
    participant Proxy as Next.js Rewrite (Dev) / Reverse Proxy (Prod)
    participant FastAPI as FastAPI Backend (Python)
    participant DB as PostgreSQL 19 (Docker)

    Browser->>Proxy: POST /api/v1/transactions (JSON + Cookies + X-CSRF-Token)
    Proxy->>FastAPI: Forward POST /api/v1/transactions
    FastAPI->>FastAPI: Validate Pydantic schema + verify session & CSRF (deps.py)
    FastAPI->>DB: SQL INSERT journal_entries & journal_lines (SQLAlchemy + psycopg)
    DB-->>FastAPI: Commit OK
    FastAPI-->>Proxy: 201 Created (TransactionResponse JSON)
    Proxy-->>Browser: 201 Created (TransactionResponse JSON)
```

**Internal Layered Communication:**

```mermaid
flowchart LR
    subgraph FE["Frontend (Next.js / React)"]
        Pages["Pages (src/app/*/page.tsx)"]
        Comps["Components (AppShell, AuthProvider, RequireOnboardedUser, UI Primitives)"]
        LibAPI["API Clients (src/lib/api/*.ts -> client.ts)"]
        Pages --> Comps
        Pages --> LibAPI
        Comps --> LibAPI
    end

    subgraph BE["Backend (FastAPI / Python)"]
        Routers["Routers (app/api/v1/*.py) + deps.py"]
        Schemas["Pydantic Schemas (app/schemas/*.py)"]
        Services["Domain Services (app/services/*.py)"]
        Ledger["Ledger Engine (app/services/ledger.py)"]
        Models["SQLAlchemy Models (app/models/*.py)"]
        Routers --> Schemas
        Routers --> Services
        Services --> Ledger
        Services --> Models
        Ledger --> Models
    end

    DB[("PostgreSQL 19")]
    LibAPI -- "HTTP /api/v1/* (JSON + Cookies + CSRF)" --> Routers
    Models -- "SQLAlchemy Session (psycopg)" --> DB
```

**Structural vs. Non-Structural Changes:**
- **Structural changes:** Adding `multipart/form-data` uploads and `AttachmentStorage` ([ADR-0008](./adr/0008-receipt-and-file-attachments.md)), moving `category_id` to `journal_lines` ([ADR-0006](./adr/0006-split-transactions-line-categorization.md)), or introducing Redis/background workers in a future SaaS phase.
- **Additive changes:** Adding a new workspace route (e.g., `/goals`) or CRUD router following the existing layered pattern.

**Follow-up:**  
*Q: "Do backend services call other services?"*  
*A: "Yes, cleanly and unidirectionally—for instance, `dashboard.py` composes `account.py`, `budget.py`, `goal.py`, `transaction.py`, and `recurring.py`, while `imports.py` and `recurring.py` delegate ledger postings to `stage_manual_transaction` in `transaction.py`."*

---

### Q05: Is the backend a pure API server without template engines, and why was this chosen for portability?

**Short answer:**  
Yes. The backend is a **pure JSON REST API server** built with FastAPI and served by Uvicorn (ASGI), with zero HTML rendering. Because all business rules, validation, authentication, and double-entry invariants live behind `/api/v1/*`, I can replace the web UI or add a mobile app or CLI client without rewriting the backend.

**In Amvenor:**
- [backend/app/main.py](../backend/app/main.py) mounts only `api_v1_router` (13 routers in [backend/app/api/v1/router.py](../backend/app/api/v1/router.py)) and uniform JSON exception handlers.
- [backend/pyproject.toml](../backend/pyproject.toml) includes no template engine dependency.

**Follow-up:**  
*Q: "Would cookie-based auth work for a future native mobile app?"*  
*A: "Native clients can store cookies, or I can add an alternative token-header dependency in `backend/app/api/deps.py` alongside cookies without changing any domain service or route."*

---

### Q06: What is a REST API, and how is it applied across Amvenor?

**Short answer:**  
A **REST API** models communication around domain resources (`/accounts`, `/transactions`, `/goals`) manipulated via standard HTTP methods (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`) and status codes (`200`, `201`, `204`, `401`, `403`, `404`, `409`, `413`, `422`). Every frontend feature communicates exclusively through `/api/v1/`.

**HTTP Method Semantics in Amvenor:**
- **`GET` (Safe reads, zero side effects):** Listing resources, loading dashboard summaries, and exporting files. Per [ADR-0007](./adr/0007-recurring-transactions-execution-model.md), `GET` never auto-posts recurring transactions—it only reports `due_count` and `is_due`.
- **`POST` (Create or explicit action):** Resource creation (`201 Created`) and explicit CSRF-protected actions (`/recurring/process-due`, `/budgets/copy-previous`, `/imports/csv/commit`).
- **`PUT` (Full replacement):** `PUT /api/v1/transactions/{id}` posts an atomic reversal plus a full superseding entry.
- **`PATCH` (Partial update):** `PATCH /api/v1/accounts/{id}`, `/users/me`, `/budgets/{id}`, `/goals/{id}` update selected fields.
- **`DELETE` (Deletion):** Removes or logically reverses a resource (`204 No Content`).

**Follow-up:**  
*Q: "Why use `PUT` for transactions but `PATCH` for accounts and budgets?"*  
*A: "Editing a transaction replaces the entire immutable ledger entry with a reversal and a superseding entry (`PUT`), whereas accounts and budgets support selective partial updates such as renaming or archiving (`PATCH`)."*

---

### Q07: How should internationalization (i18n) be added without breaking the API-first architecture?

**Short answer:**  
Storing UI strings in PostgreSQL and rendering them via Jinja2 would violate [ADR-0003](./adr/0003-thin-frontend-same-origin-api.md) and add pointless DB queries for static copy. The optimal solution is **frontend i18n** (such as `next-intl` with Git-tracked JSON dictionaries `messages/en.json`, `messages/it.json`), leveraging the backend's existing machine-readable error codes (`code: "account_in_use"`).

**Implementation plan:**
1. Store static UI strings in frontend JSON dictionaries.
2. Replace the hardcoded `"en-US"` locale in [frontend/src/lib/money.ts](../frontend/src/lib/money.ts) (`formatMonthLabel`) with the active user locale.
3. Map stable backend `ErrorDetail.code` values from [backend/app/core/errors.py](../backend/app/core/errors.py) to localized messages on the client.
4. Optionally store a `locale` preference column on `users` ([backend/app/models/user.py](../backend/app/models/user.py)).

**Follow-up:**  
*Q: "What about the 14 default category groups seeded at registration?"*  
*A: "Since default categories are stored per user in PostgreSQL (`backend/app/services/default_categories.py`), I would either seed them in the user's signup locale or attach a translation key to system-seeded categories."*

---

### Q08: How would Amvenor scale to a full production deployment (reverse proxy, Redis, object storage, cookies/sessions)?

**Short answer:**  
Moving to production requires infrastructure wiring rather than code rewrites: put a **reverse proxy** (Nginx/Caddy) in front of Next.js and FastAPI for HTTPS and same-origin `/api/*` routing, run multiple stateless Uvicorn/Gunicorn workers against managed PostgreSQL, and swap `LocalFilesystemStorage` for an S3/R2 adapter behind `AttachmentStorage`. **Redis** is optional initially and can be introduced later for rate limiting, hot session caching, or background job queues. Cookies and CSRF work identically over HTTPS with `SESSION_COOKIE_SECURE=true`.

**Production guardrails already enforced in code:**
- [backend/app/core/config.py](../backend/app/core/config.py) (`Settings.validate_settings`) refuses to boot in `production` if `db_echo=True` or `session_cookie_secure=False`.
- [backend/app/main.py](../backend/app/main.py) disables `/docs`, `/redoc`, and `/openapi.json` when `is_production` is `True`.
- [frontend/next.config.ts](../frontend/next.config.ts) disables Next.js dev `/api/*` rewrites in production unless `API_BACKEND_URL` is explicitly set.

**Follow-up:**  
*Q: "Would local file attachments break across multiple FastAPI containers?"*  
*A: "Yes—local disk isn't shared across replicas. That is why `ADR-0008` isolated all binary I/O behind the `AttachmentStorage` protocol (`backend/app/services/storage.py`), enabling a clean swap to S3 or R2."*

---

## 2. Tech Stack & Trade-offs

### Q09: What is the role of every technology in the stack, and why was each chosen over alternatives?

**Short answer:**  
Every component serves one focused responsibility: **PostgreSQL 19** (in **Docker**) guarantees relational and financial integrity; **Python 3.14**, **FastAPI**, **SQLAlchemy 2.x**, **Pydantic v2**, and **Alembic** form the strictly typed API and migration layer; and **Node.js 26 LTS**, **Next.js 16**, **React 19**, **TypeScript 5**, and **Tailwind CSS 4** power a thin, responsive web interface without unnecessary runtime infrastructure ([ADR-0002](./adr/0002-modular-monolith-repository.md)).

| Technology | Role in Amvenor | Why Chosen Over Alternatives |
| :--- | :--- | :--- |
| **Docker Compose** | Runs `postgres:19-alpine` identically across Linux & WSL 2 ([compose.yaml](../compose.yaml)) | Prevents host OS database drift |
| **PostgreSQL 19** | Stores 12 user-scoped tables (`NUMERIC(19, 4)`, `CHECK` regexes, `DEFERRABLE` FKs, `FOR UPDATE`) | Stronger constraints, partial unique indexes, and transactional DDL than SQLite/MySQL |
| **Python 3.14 + `uv`** | Backend runtime + deterministic `uv.lock` management | Modern typing (`StrEnum`, `Self`, PEP 695); far faster and more deterministic than `pip` |
| **FastAPI + Uvicorn** | Versioned REST API (`/api/v1/*`), DI (`Depends`), OpenAPI 3.1 | Chosen over **Flask** (no native Pydantic/OpenAPI/DI) and **Django** (too monolithic/opinionated for a pure API + custom double-entry ledger) |
| **SQLAlchemy 2.x + `psycopg` v3** | Synchronous ORM (`Mapped[...]`) + PostgreSQL driver | Simpler with Alembic and pytest (KISS) while FastAPI runs `def` routes in its threadpool |
| **Alembic** | 7 versioned schema/data migrations | Deterministic `upgrade`/`downgrade` history and `alembic check` drift detection |
| **Pydantic v2** | Strict API schemas (`extra="forbid"`) + fail-fast `.env` config (`SecretStr`) | Enforces exact `Decimal` parsing and eliminates manual validation boilerplate |
| **Argon2id (`argon2-cffi`)** | Memory-hard password hashing ([ADR-0004](./adr/0004-session-auth-and-csrf.md)) | Modern standard with clean Python 3.14 support |
| **Next.js 16 + React 19** | App Router routing, Turbopack, dev `/api/*` rewrites, stateful UI | Built-in routing and zero-CORS dev proxy ([ADR-0003](./adr/0003-thin-frontend-same-origin-api.md)) |
| **TypeScript 5 (`strict`)** | Compile-time safety across 12+ API clients and 13 pages | Catches payload mismatches and `undefined` indexing before runtime |
| **Tailwind CSS 4** | Responsive utilities and class-based Light/Dark mode | Prevents global CSS cascade conflicts and dead stylesheets |

**Follow-up:**  
*Q: "Why synchronous SQLAlchemy instead of `async` SQLAlchemy?"*  
*A: "FastAPI executes synchronous `def` routes in a threadpool without blocking the event loop, while synchronous SQLAlchemy 2.x + `psycopg` v3 keeps Alembic migrations and real PostgreSQL tests clean and predictable."*

---

### Q10: What practical advantages does strict TypeScript provide over JavaScript, and what is `frontend/src/lib/api/index.ts` for?

**Short answer:**  
TypeScript enforces **static compile-time type checking** on top of JavaScript, catching typos, missing fields, and mismatched payload types (like passing a JS `number` instead of a decimal `string` for `amount`) before runtime. [frontend/src/lib/api/index.ts](../frontend/src/lib/api/index.ts) is a **barrel file** re-exporting all API client functions, error classes, and TypeScript interfaces from one clean import path (`"@/lib/api"`).

**In Amvenor:**
- [frontend/tsconfig.json](../frontend/tsconfig.json) enables `"strict": true`, `"noUncheckedIndexedAccess": true`, `"noImplicitOverride": true`, and `"noFallthroughCasesInSwitch": true`.
- [frontend/src/lib/api/types.ts](../frontend/src/lib/api/types.ts) mirrors every backend Pydantic schema with `readonly` properties so UI code cannot mutate API responses in place.
- [frontend/src/lib/api/index.ts](../frontend/src/lib/api/index.ts) re-exports `client.ts`, `types.ts`, and all 12 domain clients (`accounts.ts`, `attachments.ts`, `auth.ts`, `budgets.ts`, `categories.ts`, `dashboard.ts`, `export.ts`, `goals.ts`, `health.ts`, `imports.ts`, `recurring.ts`, `transactions.ts`).

**Why this choice:**  
I am not a frontend-only specialist, but a **Full-Stack Developer**, and I deliberately chose strict TypeScript as a reliable engineering safety net to keep the 12+ frontend API clients safely in sync with FastAPI's Pydantic schemas, preventing runtime errors across the stack.

**Follow-up:**  
*Q: "Do TypeScript types protect against runtime JSON drift from the server?"*  
*A: "TypeScript types are erased at runtime; they keep frontend code internally consistent with `types.ts`, while runtime safety is enforced by FastAPI/Pydantic on the server and runtime type guards like `isApiErrorResponse` in `frontend/src/lib/api/client.ts`."*

---

### Q11: Why did I choose Tailwind CSS over hand-written CSS, and how are utility classes kept maintainable?

**Short answer:**  
I chose Tailwind CSS 4 because it delivers a cohesive design system (spacing, typography, neutral/semantic colors, responsive breakpoints, and dark mode) directly inside `.tsx` files without maintaining dozens of separate `.css` files prone to cascade bugs and unused rules. Developers rely on consistent naming scales and editor autocomplete rather than memorizing every token, while recurring UI patterns are extracted into shared components.

**In Amvenor:**
- [frontend/src/app/globals.css](../frontend/src/app/globals.css) is only 18 lines long: importing Tailwind v4 (`@import "tailwindcss";`), configuring class-based dark mode (`@custom-variant dark (&:where(.dark, .dark *));`), and setting base `html`/`body` colors.
- Responsive layouts (such as `hidden md:flex` in [frontend/src/components/layout/app-shell.tsx](../frontend/src/components/layout/app-shell.tsx)) require zero manual `@media` boilerplate.
- Repeated UI states are extracted into [frontend/src/components/ui/state-primitives.tsx](../frontend/src/components/ui/state-primitives.tsx) (`LoadingState`, `EmptyState`, `ErrorState`).

**Follow-up:**  
*Q: "Doesn't repeating Tailwind classes bloat CSS or HTML?"*  
*A: "Tailwind emits only the utilities actually used in `.tsx` files so the CSS bundle stays tiny, and repeated class tokens compress heavily under gzip/Brotli."*

---

### Q12: Why is Docker Compose used for PostgreSQL?

**Short answer:**  
I use Docker Compose ([compose.yaml](../compose.yaml)) to run **PostgreSQL 19** (`postgres:19-alpine`) in an isolated, health-checked container so Linux and Windows (WSL 2) environments run the exact same database version and configuration without polluting the host machine.

**In Amvenor ([compose.yaml](../compose.yaml)):**
- Binds strictly to `127.0.0.1:${POSTGRES_PORT:-5432}:5432`.
- Persists database data in a named Docker volume (`pgdata:/var/lib/postgresql`).
- Includes a `pg_isready` health check and reads credentials from root `.env`.
- FastAPI (`uv run uvicorn ...`) and Next.js (`npm run dev`) run natively on the host/WSL 2 in dev for fast hot-reload and direct IDE debugging.

**Follow-up:**  
*Q: "Why not containerize FastAPI and Next.js during development too?"*  
*A: "Running Python and Node natively gives instant reload cycles and simpler debugger/linter integration; production `Dockerfile`s can be added cleanly whenever deploying."*

---

## 3. Project Structure & Documentation

### Q13: Why is the repository organized as a layered modular monolith, and why do multiple folders share filenames?

**Short answer:**  
Per [ADR-0002](./adr/0002-modular-monolith-repository.md), Amvenor is a **layered modular monolith** split at top level into `backend/`, `frontend/`, and `docs/`. Inside `backend/app/`, files are grouped by **technical layer** (`api/v1/`, `schemas/`, `services/`, `models/`, `core/`, `db/`). Multiple folders share domain filenames (e.g., `budget.py`) because each layer isolates one responsibility instead of mixing HTTP routes, validation, business logic, and SQL tables in a single oversized file.

- `app/api/v1/budgets.py` → HTTP routes, status codes, auth/CSRF dependencies
- `app/schemas/budget.py` → Pydantic request/response contracts
- `app/services/budget.py` → Business logic, ownership checks, rollup calculations, DB commits
- `app/models/budget.py` → SQLAlchemy ORM table, columns, constraints, indexes

**Follow-up:**  
*Q: "Why group by technical layer rather than by feature folder?"*  
*A: "For ~10 domains, layer-based folders keep central registration points—Alembic model discovery (`app/models/__init__.py`) and router mounting (`app/api/v1/router.py`)—transparent and predictable."*

---

### Q14: What is the purpose and context of each file and folder across the repository?

**Short answer:**  
Root files handle environment, formatting, and Docker; `docs/` holds architecture records and technical guides; `backend/alembic/` tracks schema history; `backend/app/` implements the API, schemas, services, and ORM models; `backend/tests/` runs unit and real PostgreSQL integration tests; and `frontend/src/` implements all 13 pages, shared components, and typed API clients.

| Area | Key Paths | Purpose |
| :--- | :--- | :--- |
| **Root & Docs** | `.editorconfig`, `.gitattributes`, `.env.example`, `compose.yaml`, `README.md`, `CHANGELOG.md`, `AI_USAGE.md`, `docs/` | Cross-OS formatting, Docker PostgreSQL 19, project docs, `blueprint.md`, `ADR-0001`–`0008`, `QAs.md`, and presentation deck. |
| **Backend Config & Migrations** | `backend/.python-version`, `pyproject.toml`, `uv.lock`, `alembic.ini`, `alembic/env.py`, `alembic/versions/` (7) | Python 3.14 pin, dependencies, Ruff/mypy/pytest config, and sequential PostgreSQL migrations (head: `3d15e3707eb3`). |
| **Backend App** | `app/main.py`, `core/` (6), `db/` (2), `api/deps.py`, `api/v1/` (13 routers), `models/` (9 files / 12 tables), `schemas/` (12), `services/` (15) | FastAPI app factory, core utilities, auth/CSRF DI, REST endpoints, ORM tables, strict Pydantic contracts, and domain/ledger/storage services. |
| **Backend Tests** | `backend/tests/conftest.py` + 21 test modules | Isolated `POSTGRES_TEST_DB` harness with Alembic upgrade, 12-table truncation, temp attachment dir, and 81 automated tests. |
| **Frontend** | `frontend/package.json`, `tsconfig.json`, `next.config.ts`, `public/images/`, `src/app/` (13 pages + icons), `src/components/`, `src/lib/` | Strict TypeScript Next.js 16 app, same-origin `/api/*` rewrite, `BrandLogo`, `AppShell`, `AuthProvider`, `BigInt` money helpers, and 12 domain API clients. |

**Follow-up:**  
*Q: "What is the fastest way to trace a button click end to end?"*  
*A: "`frontend/src/app/<route>/page.tsx` → `frontend/src/lib/api/<domain>.ts` → `backend/app/api/v1/<domain>.py` → `backend/app/services/<domain>.py` → `backend/app/models/<domain>.py`."*

---

### Q15: What are ADRs (`Decision`, `Rationale`, `Deferred`), why are they used, and how do `ADR-0001`–`ADR-0008` map to the codebase?

**Short answer:**  
An **Architecture Decision Record (ADR)** documents one structural decision alongside its engineering reasoning. Code shows *what* the system does and Git shows *when* it changed, whereas ADRs permanently explain *why*. Each ADR organizes **Decision** (binding choice), **Rationale** (trade-offs and benefits), and **Deferred** (scope deliberately postponed).

| ADR | Title | Core Decision | Primary Code Implementation |
| :--- | :--- | :--- | :--- |
| **[ADR-0001](./adr/0001-mvp-scope-single-currency.md)** | MVP Scope & Single-Currency Constraint | Lock `base_currency` after first financial record; persist ISO 4217 `currency` on all tables | `services/user.py`, `services/account.py`, `services/dashboard.py` |
| **[ADR-0002](./adr/0002-modular-monolith-repository.md)** | Modular Monolith in a Single Repository | Single repo (`backend/`, `frontend/`, `docs/`); avoid Redis/Celery/microservices until justified | Monorepo layout, [compose.yaml](../compose.yaml) |
| **[ADR-0003](./adr/0003-thin-frontend-same-origin-api.md)** | Thin Frontend & Same-Origin `/api` Boundary | FastAPI owns all business logic and DB access; same-origin `/api/*` eliminates CORS | `frontend/next.config.ts`, `frontend/src/lib/api/client.ts` |
| **[ADR-0004](./adr/0004-session-auth-and-csrf.md)** | DB-Backed Sessions, Argon2id & CSRF | Opaque SHA-256 sessions in `user_sessions` (`HttpOnly` cookie), Argon2id, per-session CSRF | `models/session.py`, `core/security.py`, `services/auth.py`, `api/deps.py` |
| **[ADR-0005](./adr/0005-minimal-double-entry-ledger.md)** | Minimal Double-Entry Ledger & Precision | Hidden system accounts, zero-sum append-only lines, `NUMERIC(19, 4)`, `DEFERRABLE` FKs | `models/account.py`, `models/ledger.py`, `core/money.py`, `services/ledger.py` |
| **[ADR-0006](./adr/0006-split-transactions-line-categorization.md)** | Split Transactions & Line Categorization | Move `category_id` to `journal_lines`, add `memo` + `line_order` (2–50 splits), per-split CSV | Migration `49fa73acfe1a`, `models/ledger.py`, `services/transaction.py`, `export.py` |
| **[ADR-0007](./adr/0007-recurring-transactions-execution-model.md)** | Recurring Transactions & Execution | PostgreSQL `recurring_rules` + `recurring_occurrences` (`UNIQUE`), explicit `POST` execution | Migration `6c614c2205af`, `models/recurring.py`, `core/dates.py`, `services/recurring.py` |
| **[ADR-0008](./adr/0008-receipt-and-file-attachments.md)** | Receipt & File Attachments | `AttachmentStorage` protocol, opaque keys, magic-byte validation, sandboxed streaming | Migration `3d15e3707eb3`, `models/attachment.py`, `services/storage.py`, `attachment.py` |

**Follow-up:**  
*Q: "Were items listed in early `Deferred` sections eventually implemented?"*  
*A: "Yes—`ADR-0001` and `ADR-0005` deferred splits, budgets, recurring rules, goals, CSV import, and attachments, all of which were delivered in Phases 9 and 10."*

---

### Q16: What is `docs/blueprint.md` and what role does it play?

**Short answer:**  
[docs/blueprint.md](./blueprint.md) is Amvenor's **master product specification and architectural map**, defining product vision, delivered MVP scope, multi-phase roadmap (Phases 9–12), non-negotiable financial and Git conventions, technical risks with mitigations, and the ADR index.

**Follow-up:**  
*Q: "How does `docs/blueprint.md` differ from `README.md`?"*  
*A: "`README.md` focuses on quick onboarding, capabilities, and local setup commands, whereas `docs/blueprint.md` captures product scope boundaries, roadmap phases, and risk mitigations."*

---

### Q17: How is documentation balanced across `README.md`, `docs/`, docstrings, and OpenAPI?

**Short answer:**  
I follow a layered **Documentation Pyramid**: keep `README.md` concise with a folder-level tree and verified commands; keep architectural context and ADRs in `docs/`; rely on strict static types plus targeted docstrings for subtle invariants inside code; and let FastAPI auto-generate OpenAPI/Swagger (`/docs`) and ReDoc (`/redoc`) directly from Pydantic schemas so endpoint docs never drift.

**Follow-up:**  
*Q: "Why avoid writing a separate documentation file for every `.py` or `.tsx` file?"*  
*A: "Per-file external docs quickly go stale and duplicate what strict types and inline docstrings already communicate directly next to the code."*

---

### Q18: What are the `__init__.py` files for, why are there 8 of them, and how does `app/models/__init__.py` differ?

**Short answer:**  
In Python, `__init__.py` marks directories as explicit packages so `mypy`, `pytest`, and Alembic resolve imports predictably. Amvenor has **8 `__init__.py` files** under `backend/app/`: **7 are empty package markers**, while [backend/app/models/__init__.py](../backend/app/models/__init__.py) imports `Base`, all 12 ORM models, and their enums in `__all__` so `from app.models import Base` in [backend/alembic/env.py](../backend/alembic/env.py) automatically registers every table on `Base.metadata`.

**Follow-up:**  
*Q: "What happens if you add a new model file and forget to import it in `app/models/__init__.py`?"*  
*A: "Alembic will not detect the table on `Base.metadata`, producing an empty autogenerated migration."*

---

### Q19: Why are backend endpoints versioned under `api/v1`?

**Short answer:**  
`v1` denotes **API Version 1**, matching `Settings.api_v1_prefix` (`/api/v1`). Versioning from day one allows future breaking contract changes to ship under `/api/v2` without disrupting existing `/api/v1` clients.

**Follow-up:**  
*Q: "When would you introduce `/api/v2`?"*  
*A: "Only for breaking changes like removing or renaming fields; backward-compatible additions like adding `splits` and `attachments` to `TransactionResponse` remain in `v1`."*

---

### Q20: Why are some filenames singular in the backend (`account.py`) and plural in routers/frontend (`accounts.py`, `/accounts`)?

**Short answer:**  
Domain/entity layers (`models/`, `schemas/`, `services/`) are **singular** (`account.py`, `budget.py`, `goal.py`) because they model a single domain entity (with `imports.py` plural to avoid Python's reserved `import` keyword), whereas REST routers, URLs, and frontend API clients (`api/v1/accounts.py`, `/accounts`, `lib/api/accounts.ts`) are **plural** because they expose REST resource collections.

**Follow-up:**  
*Q: "Why is `export` singular (`/export`, `export.py`)?"*  
*A: "Because `export` represents an operational action/workspace rather than a CRUD collection."*

---

### Q21: How do modular imports, strict typing, PEP standards, and structural constraints bring Java-grade discipline to Python?

**Short answer:**  
Python does not enforce rigid typing or module structure by default, so I deliberately combined explicit static annotations everywhere (`mypy --strict` + `pydantic.mypy`), focused function-oriented modules, closed Pydantic schemas (`ConfigDict(extra="forbid")`), `Protocol` interfaces (`AttachmentStorage`), immutable `frozen=True` settings, zero `Any` casts (`object` + `isinstance()` narrowing), and PostgreSQL-level `CHECK`/`UNIQUE`/`FK` constraints.

- Explicit `from app.services.budget import create_budget` imports make dependencies clear and avoid filename clashes with `app/models/budget.py`, while [backend/app/api/v1/router.py](../backend/app/api/v1/router.py) uses module imports (`accounts.router`, `budgets.router`) to avoid 13 colliding `router` variables.

**Follow-up:**  
*Q: "Isn't explicitly annotating local variables redundant when `mypy` can infer them?"*  
*A: "Python does not require local annotations, but explicit types keep code reviews and walkthroughs immediately transparent without relying on IDE hover hints."*

---

## 4. Domain, Double-Entry Ledger & Database

### Q22: How is double-entry bookkeeping abstracted and implemented in the backend?

**Short answer:**  
Every financial event is stored as an immutable `JournalEntry` header paired with two or more `JournalLine` postings whose signed amounts sum strictly to **zero** (`SUM(amount) = 0`) per currency. To hide accounting jargon from users, the backend lazily provisions three hidden system counter-accounts (`equity`, `income`, `expense`; `is_system = true`) per `(user_id, currency)` inside `accounts`. No router or domain service writes ledger rows directly—every feature (manual transactions, opening balances, recurring rules, and CSV imports) flows through the single choke point `post_journal_entry()` in [backend/app/services/ledger.py](../backend/app/services/ledger.py) (or `stage_manual_transaction()` in [backend/app/services/transaction.py](../backend/app/services/transaction.py)).

**Sign convention (`ADR-0005`, Debit = `+`, Credit = `-`):**

| Event | Money Account Line (`is_system = false`) | Counter-Account Line(s) | Sum |
| :--- | :--- | :--- | :---: |
| **Opening Balance (`+1000`)** | Bank `+1000.00` | System `equity` `-1000.00` | `0.00` |
| **Income (`+2500`)** | Bank `+2500.00` | System `income` `-2500.00` (with `category_id`) | `0.00` |
| **Expense (`-85.40`)** | Credit Card `-85.40` | System `expense` `+85.40` (with `category_id`) | `0.00` |
| **Split Expense (`-120.50`)** | Bank `-120.50` (`line_order=0`) | System `expense` `+55.50`, `+40.00`, `+25.00` (`line_order=1..3`) | `0.00` |
| **Transfer (`285.40`)** | Source Bank `-285.40` | Dest Credit Card `+285.40` | `0.00` |
| **Delete / Reversal** | Negates every original line (`-amount`) on the **original `transaction_date`** | Negates every counter-line | `0.00` |

- Account balances derive via `COALESCE(SUM(journal_lines.amount), 0)` (`get_account_balances`).
- Monthly cashflow aggregates lines on system `income`/`expense` accounts, automatically excluding opening balances and transfers and netting reversals.
- System accounts and reversed entries are hidden in user-facing API responses, while full JSON export (`GET /api/v1/export/data.json`) exposes the complete immutable `journal_entries` audit log.

**Follow-up:**  
*Q: "Why does a reversal use the original `transaction_date` instead of today's date?"*  
*A: "So editing or deleting last month's transaction cleanly cancels it in last month's dashboard and budgets, while `created_at` preserves the exact audit timestamp (`ADR-0005`)."*

---

### Q23: Which DBMS is used and why, and what is the complete 12-table relational model?

**Short answer:**  
I chose **PostgreSQL 19** (`postgres:19-alpine`) for exact `NUMERIC(19, 4)` arithmetic, expressive regex `CHECK` constraints, partial unique indexes (`uq_accounts_user_system_type_currency`), `DEFERRABLE INITIALLY DEFERRED` foreign keys, and row-level `SELECT ... FOR UPDATE` locking. All **12 user-scoped tables** are managed across 7 Alembic migrations in `backend/alembic/versions/` (head `3d15e3707eb3`):

1. **`users`**: `id` (UUID PK), unique normalized `email`, `password_hash` (Argon2id), `display_name`, nullable ISO 4217 `base_currency`, `is_active`, timestamps.
2. **`user_sessions`**: `id`, `user_id` (CASCADE), unique 64-char SHA-256 `token_hash`, `csrf_token`, `created_at`, `last_seen_at`, `expires_at`, `revoked_at`.
3. **`accounts`**: User money accounts (`cash`, `bank`, `credit_card`) and hidden system accounts (`equity`, `income`, `expense`), `currency`, `is_system`, `is_archived`.
4. **`categories`**: Two-level tree (`parent_id` self-FK DEFERRED), `name`, `kind` (`income`/`expense`), `is_default`, `is_archived`.
5. **`journal_entries`**: Immutable event headers (`entry_type`, `transaction_date`, `description`, `notes`, `reverses_entry_id`, `supersedes_entry_id`).
6. **`journal_lines`**: Immutable postings (`entry_id`, `account_id`, `category_id`, `currency`, `amount NUMERIC(19, 4) <> 0`, `memo`, `line_order`).
7. **`budgets`**: Monthly expense limits (`UNIQUE (user_id, category_id, month)`, `amount > 0`).
8. **`recurring_rules`**: Repeating transaction templates (`frequency`, `interval 1..365`, `start_date`, `end_date`, `next_run_date`, `is_active`).
9. **`recurring_occurrences`**: Idempotency log (`UNIQUE (rule_id, scheduled_date)`, `status` = `posted`/`skipped`, `journal_entry_id`).
10. **`savings_goals`**: Virtual targets (`target_amount > 0`, optional `target_date` and `linked_account_id`, `is_archived`).
11. **`savings_goal_contributions`**: Signed deposits/withdrawals (`amount <> 0`, `contribution_date`, `note`).
12. **`transaction_attachments`**: Receipt metadata (`original_filename`, allowlisted `content_type`, `size_bytes <= 5242880`, `sha256_hex`, unique `storage_key`).

```mermaid
erDiagram
    users ||--o{ user_sessions : "has"
    users ||--o{ accounts : "owns"
    users ||--o{ categories : "owns"
    users ||--o{ journal_entries : "owns"
    users ||--o{ budgets : "owns"
    users ||--o{ recurring_rules : "owns"
    users ||--o{ recurring_occurrences : "owns"
    users ||--o{ savings_goals : "owns"
    users ||--o{ savings_goal_contributions : "owns"
    users ||--o{ transaction_attachments : "owns"

    categories ||--o{ categories : "parent_id"
    journal_entries ||--o{ journal_lines : "contains"
    journal_entries |o--o| journal_entries : "reverses_entry_id"
    journal_entries |o--o{ journal_entries : "supersedes_entry_id"
    accounts ||--o{ journal_lines : "posted_to"
    categories |o--o{ journal_lines : "categorizes"
    categories ||--o{ budgets : "budgeted_by"
    accounts ||--o{ recurring_rules : "source_account"
    accounts |o--o{ recurring_rules : "destination_account"
    categories |o--o{ recurring_rules : "categorizes"
    recurring_rules ||--o{ recurring_occurrences : "generates"
    journal_entries |o--o{ recurring_occurrences : "materialized_as"
    accounts |o--o{ savings_goals : "linked_account"
    savings_goals ||--o{ savings_goal_contributions : "funded_by"
    journal_entries ||--o{ transaction_attachments : "has_receipts"
```

**Follow-up:**  
*Q: "Why UUID primary keys instead of auto-incrementing integers?"*  
*A: "UUIDs prevent ID enumeration, allow server-generated opaque attachment keys (`{user_id}/{attachment_id}`) before commit, and scale cleanly across distributed backups."*

---

### Q24: What is the `memo` field in `journal_lines`, and how does it flow end to end?

**Short answer:**  
`journal_lines.memo` (`VARCHAR(200)`, nullable, added in [ADR-0006](./adr/0006-split-transactions-line-categorization.md) / migration `49fa73acfe1a`) stores an **optional per-split note** on split income/expense transactions (distinct from `journal_entries.notes`, which annotates the whole transaction). Single-category entries, transfers, and opening balances keep `memo = NULL`.

```mermaid
flowchart TD
    U["1. User Action (/transactions): Enables splits & enters per-split Memo"]
    FE_PAGE["2. Frontend Page: transactions/page.tsx (SplitDraftRow.memo -> TransactionSplitInput)"]
    FE_API["3. API Client: lib/api/transactions.ts -> client.ts (POST / PUT + X-CSRF-Token)"]
    BE_ROUTE["4. FastAPI Router: app/api/v1/transactions.py (post_transaction / put_transaction)"]
    BE_SCHEMA["5. Pydantic Schema: app/schemas/transaction.py (TransactionSplitInput.normalize_memo)"]
    BE_SVC["6. Services: transaction.py & ledger.py (PostingSpec.memo; copied on reversals)"]
    DB[("7. PostgreSQL: journal_lines.memo (VARCHAR(200), CHECK non-blank)")]

    U --> FE_PAGE --> FE_API --> BE_ROUTE --> BE_SCHEMA --> BE_SVC --> DB
```

`memo` is rendered in `/transactions`, exported as `split_memo` (formula-sanitized) in CSV export, and exported on `ExportJournalLine.memo` in JSON export.

**Follow-up:**  
*Q: "Can a `memo` be updated in place with SQL `UPDATE`?"*  
*A: "No—`journal_lines` is append-only (`ADR-0005`). `PUT /api/v1/transactions/{id}` posts a reversal copying old memos plus a new superseding entry with updated memos."*

---

### Q25: What does `DEFERRABLE INITIALLY DEFERRED` mean on foreign keys, and why is it used?

**Short answer:**  
In PostgreSQL, `DEFERRABLE INITIALLY DEFERRED` delays foreign-key validation until **`COMMIT`** instead of checking after each individual SQL statement. I apply it on all intra-user protective foreign keys (`accounts`, `categories`, `journal_entries`, `journal_lines`, `budgets`, `recurring_rules`, `recurring_occurrences`, `savings_goals`, `transaction_attachments`) so that:
- **Accidental direct deletes** of referenced accounts, categories, or entries fail at `COMMIT` (`IntegrityError` / guarded by `409`).
- **GDPR hard-delete of a `User`** (`ON DELETE CASCADE`) erases all 12 tables cleanly in one transaction regardless of cascade order, verified by `test_protective_fks_block_direct_delete_while_gdpr_user_delete_cascades` in [backend/tests/test_ledger_schema_integration.py](../backend/tests/test_ledger_schema_integration.py).

In data migration `49fa73acfe1a`, `op.execute("SET CONSTRAINTS ALL IMMEDIATE")` flushes pending deferred trigger events after backfill `UPDATE`s before running `ALTER TABLE`.

**Follow-up:**  
*Q: "Does `DEFERRED` hurt query performance?"*  
*A: "Negligibly—PostgreSQL performs the exact same integrity check, simply at transaction commit rather than per statement."*

---

### Q26: How easily does the layered structure scale when adding a new domain table?

**Short answer:**  
Adding a new domain (as done in Phases 9.2–9.4 and 10.2) is almost entirely **additive**, touching existing files in only a handful of one-line registration points:
1. Create `app/models/<domain>.py`, add the `User` relationship, export in `app/models/__init__.py`.
2. Generate and apply an Alembic migration.
3. Create `app/schemas/<domain>.py`, `app/services/<domain>.py`, `app/api/v1/<domain>.py`, and register in `app/api/v1/router.py`.
4. Add unit/integration tests and include the table in `conftest.py` truncation.
5. Hook into `has_financial_records()` (`services/user.py`) and JSON export (`services/export.py`) if currency-denominated.
6. Add types/client in `frontend/src/lib/api/`, create `src/app/<domain>/page.tsx`, and add a link in `app-shell.tsx`.

**Follow-up:**  
*Q: "What about runtime scalability for many concurrent users?"*  
*A: "Because FastAPI holds no in-memory session state, I can scale horizontally with multiple FastAPI workers behind a reverse proxy, add DB pooling, and switch `AttachmentStorage` to S3/R2."*

---

### Q27: What does "drift" mean for derived account balances and savings goal allocations?

**Short answer:**  
**Data drift** occurs when a stored summary column falls out of sync with its underlying records due to bugs or concurrent updates. Neither `accounts` nor `savings_goals` stores a redundant balance/total column—balances are always derived via `SUM(journal_lines.amount)` and goal progress via `SUM(savings_goal_contributions.amount)`, making drift mathematically impossible.

*(Similarly, [ADR-0007](./adr/0007-recurring-transactions-execution-model.md) prevents **date drift**—e.g., Jan 31 → Feb 28 → Mar 28—by anchoring monthly/yearly runs to `start_date.day` with month-end clamping in `advance_recurring_date`.)*

**Follow-up:**  
*Q: "Won't `SUM()` become slow with tens of thousands of rows?"*  
*A: "With composite indexes (`ix_journal_lines_account_id_currency`, `ix_savings_goal_contributions_goal_id_date`), PostgreSQL aggregates thousands of user rows in sub-millisecond time."*

---

### Q28: What is `schema_version` (`"1.5"`) in the JSON export, and why provide full account export without a JSON restore button?

**Short answer:**  
`schema_version` (`Literal["1.5"]` in [backend/app/schemas/export.py](../backend/app/schemas/export.py)) is a project-specific format version tag tracking the evolution of Amvenor's JSON export (`"1.0"` MVP → `"1.1"` splits → `"1.4"` budgets/recurring/goals → `"1.5"` attachments metadata). Full JSON export (`GET /api/v1/export/data.json`) guarantees **zero vendor lock-in, full ledger auditability, and GDPR Article 20 data portability**—users can inspect, archive, or analyze their entire financial history at any time, while CSV export already supports round-trip re-import on `/import` (`type_column` mode).

**Follow-up:**  
*Q: "Why is `schema_version` `"1.5"` while the app release is `v1.0.0`?"*  
*A: "The app tag follows SemVer for the overall platform, whereas `schema_version` tracks only structural revisions of the exported JSON document."*

---

### Q29: Why do `backend/app/schemas/` and `backend/app/models/` not match 1-to-1?

**Short answer:**  
`models/` defines **PostgreSQL tables** (9 files / 12 tables), whereas `schemas/` defines **HTTP API contracts** (12 files). Features like `dashboard`, `export`, `imports`, and `auth` aggregate or transform data across existing tables without needing dedicated tables of their own. Keeping ORM models separate from Pydantic schemas also prevents leaking internal fields (`password_hash`, `storage_key`) and lets API responses expose derived fields (`balance`, `current_amount`).

**Follow-up:**  
*Q: "Why not use SQLModel to merge models and schemas?"*  
*A: "In a double-entry financial system, internal ledger tables (`JournalEntry`/`JournalLine`) differ substantially from user-facing API payloads (`TransactionResponse`), so separating SQLAlchemy 2.x and Pydantic v2 is cleaner and stronger under `mypy --strict`."*

---

### Q30: Why store receipt attachments outside PostgreSQL (`AttachmentStorage`), and what is stored in the DB?

**Short answer:**  
Storing 5 MiB binary blobs in PostgreSQL `BYTEA` bloats database storage, pollutes buffer cache, and slows down backups. Instead, PostgreSQL stores lightweight metadata in `transaction_attachments` (filename, magic-byte MIME type, size, SHA-256 hash, and an opaque server-generated relative `storage_key` = `{user_id}/{attachment_id}`), while raw bytes live behind the `AttachmentStorage` protocol ([backend/app/services/storage.py](../backend/app/services/storage.py), [ADR-0008](./adr/0008-receipt-and-file-attachments.md)).

| Factor | PostgreSQL `BYTEA` | `AttachmentStorage` + DB Metadata (Amvenor) |
| :--- | :--- | :--- |
| **DB Performance & RAM** | Blobs pollute buffer cache and slow scans | PostgreSQL stays lean; FastAPI streams 64 KiB chunks |
| **Storage Cost** | Expensive DB SSD tier | Cheap object/filesystem storage (S3/R2 ready) |
| **Backups** | Single atomic dump, but huge & slow | Tiny, fast `pg_dump` + separate blob bucket backup |

**Follow-up:**  
*Q: "What if the server crashes between committing metadata deletion and deleting the file on disk?"*  
*A: "An unreferenced orphan file remains safely inaccessible (no DB row points to it) and can be swept periodically by comparing disk keys against `transaction_attachments.storage_key`."*

---

### Q31: How is archiving implemented across database, backend, and frontend, and why prefer archiving over deletion?

**Short answer:**  
Archiving uses a boolean flag (`is_archived = false` on `accounts`, `categories`, and `savings_goals`; `is_active = true` for pausing `recurring_rules`). Because financial records referenced by ledger entries, budgets, recurring rules, or goals cannot be deleted without breaking historical integrity, `DELETE` returns `409 account_in_use` / `409 category_in_use` and directs users to archive instead.

- **Backend:** `GET` endpoints default to `?include_archived=false`; write services block archived entities (`409 account_archived` / `category_archived` / `goal_archived`); `PATCH` toggles `is_archived`; system accounts have a DB constraint `NOT (is_system = true AND is_archived = true)`.
- **Frontend:** Workspaces provide a *"Show archived"* toggle, amber `Archived` badges, and **Archive / Restore** actions.

**Follow-up:**  
*Q: "Do archived accounts count toward the Dashboard's Total Balance?"*  
*A: "No—`get_dashboard_summary()` sums active accounts (`include_archived=False`), while full JSON export includes both active and archived accounts."*

---

## 5. Backend: FastAPI & Python

### Q32: Why do some FastAPI callbacks (`lifespan`, exception handlers) declare parameters that appear unused?

**Short answer:**  
FastAPI and Starlette invoke registered callbacks with fixed signatures—for example, `lifespan(application: FastAPI)` in [backend/app/main.py](../backend/app/main.py) and `_handle_app_error(request: Request, exc: Exception)` in [backend/app/core/errors.py](../backend/app/core/errors.py). Removing the parameter would raise a `TypeError` at runtime, and keeping its explicit annotation satisfies `mypy --strict`.

**Follow-up:**  
*Q: "Why doesn't Ruff flag those parameters?"*  
*A: "Ruff's `F841` checks unused local variables rather than callback signature parameters (`ARG` is intentionally not enabled in `pyproject.toml`)."*

---

### Q33: What is `TYPE_CHECKING`, and why is it used in all 9 SQLAlchemy model files?

**Short answer:**  
`typing.TYPE_CHECKING` is `False` at Python runtime and `True` during static analysis (`mypy` / Pyright). Paired with `from __future__ import annotations`, putting cross-model imports (e.g., `User` ↔ `Account`) inside `if TYPE_CHECKING:` prevents **circular import crashes** at runtime while giving `mypy --strict` full type visibility over every `Mapped[list[...]]` relationship.

**Follow-up:**  
*Q: "How does SQLAlchemy resolve relationships if related models aren't imported at runtime?"*  
*A: "SQLAlchemy resolves stringified class names lazily from its registry once all models are imported through `backend/app/models/__init__.py`."*

---

### Q34: What are Pydantic and `@field_validator`, and how are they used across Amvenor?

**Short answer:**  
**Pydantic v2** validates and serializes external inputs (API JSON payloads and `.env` settings) into strongly typed Python objects, rejecting invalid data with structured `422` errors. `@field_validator` runs custom per-field cleaning/checks on `@classmethod`s—using `mode="after"` to trim strings, lowercase emails, and uppercase ISO currency codes, and **`mode="before"`** on monetary fields (`parse_money_input` in [backend/app/core/money.py](../backend/app/core/money.py)) to **reject JSON `float` and `bool` values before Pydantic coerces them**.

Cross-field invariants (such as verifying that 2–50 `splits` sum strictly to `amount` in `TransactionPayload`) use `@model_validator(mode="after")`. All request schemas declare `ConfigDict(extra="forbid")` to reject unexpected keys.

**Follow-up:**  
*Q: "Why does `@field_validator` always sit above `@classmethod`?"*  
*A: "Because field validation executes before the model instance (`self`) is constructed, so Pydantic invokes it on the class (`cls`)."*

---

### Q35: What is FastAPI's `APIRouter` (`tags` parameter), and why do collection routes use path `""`?

**Short answer:**  
`APIRouter` splits endpoints across 13 focused domain files in `backend/app/api/v1/` mounted under `/api/v1` via [backend/app/api/v1/router.py](../backend/app/api/v1/router.py), where `tags=["accounts"]` groups routes neatly in Swagger UI (`/docs`) and ReDoc (`/redoc`). Using `""` instead of `"/"` on a prefixed router like `APIRouter(prefix="/accounts")` registers `/api/v1/accounts` **without a trailing slash**, avoiding unnecessary `307 Temporary Redirect` responses.

**Follow-up:**  
*Q: "Why import routers explicitly in `router.py` instead of dynamic auto-discovery?"*  
*A: "Explicit imports keep static analysis (`mypy`, `ruff`) and IDE jump-to-definition 100% deterministic."*

---

### Q36: Where and why are streams used in Amvenor?

**Short answer:**  
Streams process data incrementally instead of buffering large files in RAM:
1. **Attachment downloads ([backend/app/api/v1/attachments.py](../backend/app/api/v1/attachments.py)):** `LocalFilesystemStorage.open_stream(key)` yields a `BinaryIO` streamed in `64 KiB` chunks via `StreamingResponse` and `_iter_stream_and_close` (guaranteeing `stream.close()` in `finally:`).
2. **Bounded chunked uploads (`attachments.py` & `imports.py`):** `_read_bounded_upload()` reads in `64 KiB` chunks and immediately aborts with `413 file_too_large` once the cap is exceeded (2 MiB CSV / 5 MiB receipt).
3. **In-memory text streams (`io.StringIO`):** Used in `services/export.py` and `services/imports.py` for RFC 4180 CSV generation and parsing.

**Follow-up:**  
*Q: "Why wrap the download generator in `try ... finally: stream.close()`?"*  
*A: "To guarantee the OS file descriptor closes even if a client disconnects mid-download."*

---

### Q37: Are `# type: ignore` comments used in Amvenor, and what is the difference between `self` and `Self`?

**Short answer:**  
There are **0 `# type: ignore` comments** in the backend codebase. A common place `# type: ignore[call-arg]` appears in Pydantic projects is calling `Settings()` without constructor args; I solved that cleanly in [backend/app/core/config.py](../backend/app/core/config.py) (`Settings.from_env`) by unpacking an empty typed `overrides: dict[str, Any] = {}`.

As for **`self` vs. `Self`**: lowercase `self` is the runtime instance reference inside instance methods, whereas uppercase `typing.Self` is a static return type meaning *"an instance of this class or whichever subclass invokes the method"*—used on `Settings.from_env(cls) -> Self` so test subclasses like `IsolatedSettings` keep their own inferred type under `mypy --strict`.

**Follow-up:**  
*Q: "Why do `@classmethod`s take `cls` instead of `self`?"*  
*A: "Because class methods are invoked on the class itself before an instance exists."*

---

### Q38: How are type checking, type inference, and type narrowing applied across the stack?

**Short answer:**  
**Type checking** verifies types statically before execution (`mypy --strict` and `tsc --noEmit`); **type inference** deduces local types automatically; and **type narrowing** uses runtime checks (`isinstance(...)`, `is not None`, or TypeScript type guards) to refine broad types (`object`, `unknown`, unions) into concrete types without unsafe `Any` casts.

- **Backend:** `get_app_settings` in [backend/app/api/deps.py](../backend/app/api/deps.py) reads `request.app.state.settings` as `object` and narrows via `isinstance(settings, Settings)`.
- **Frontend:** [frontend/src/lib/api/client.ts](../frontend/src/lib/api/client.ts) uses custom type predicates (`isRecord`, `isApiErrorResponse(value: unknown): value is ApiErrorResponse`) to narrow parsed JSON safely.

**Follow-up:**  
*Q: "Why prefer `object` + `isinstance()` over `Any`?"*  
*A: "`Any` disables type checking silently, whereas `object` forces an explicit runtime proof before accessing attributes."*

---

### Q39: Why does `AttachmentStorage` use `...` in method bodies, and what are `.pyi` and `.pyw` files?

**Short answer:**  
Inside a `typing.Protocol` ([backend/app/services/storage.py](../backend/app/services/storage.py)), `...` (`Ellipsis`) is the PEP 484/544 convention indicating an interface method signature with no implementation body. `LocalFilesystemStorage` provides the concrete implementation, and `@runtime_checkable` allows `isinstance(storage, AttachmentStorage)` verification in `deps.py`.

Regarding extensions: **`.py`** is standard executable Python (used everywhere in Amvenor with inline type annotations); **`.pyi`** is a type-only stub file for untyped/C-extension libraries (referenced only as a standard rule in `.editorconfig`); and **`.pyw`** is a Windows GUI script that suppresses the console window (unused in a Linux/WSL 2 web API).

**Follow-up:**  
*Q: "Do any dependencies rely on `.pyi` stubs?"*  
*A: "Yes—`mypy` uses `.pyi` stubs from `typeshed` and installed packages inside `.venv` to type-check standard library and native C extensions."*

---

### Q40: What is MIME, and how does Amvenor prevent MIME spoofing?

**Short answer:**  
**MIME** (e.g., `application/json`, `text/csv`, `image/png`, `application/pdf`) identifies media content types in HTTP `Content-Type` headers. Because attackers can spoof filenames and client headers (such as uploading HTML/SVG renamed to `.png` for stored XSS), `detect_allowed_content_type()` in [backend/app/services/attachment.py](../backend/app/services/attachment.py) inspects leading **magic bytes** (`ÿØÿ` JPEG, `PNG

` PNG, `RIFF....WEBP` WebP, `%PDF-` PDF), rejecting everything else (including SVG and HTML) with `422 unsupported_file_type` ([ADR-0008](./adr/0008-receipt-and-file-attachments.md)).

**Follow-up:**  
*Q: "Why block `image/svg+xml` even though it is an image format?"*  
*A: "SVG is XML capable of embedding executable `<script>` tags, making it a stored XSS vector."*

---

### Q41: How do `async def`, `@asynccontextmanager`, and FastAPI's `lifespan` work in Amvenor?

**Short answer:**  
`async def` defines an asyncio coroutine, and `@asynccontextmanager` converts an `async def` generator (`yield`) into an async startup/shutdown manager used by FastAPI's **`lifespan`**. In [backend/app/main.py](../backend/app/main.py), `lifespan` guarantees `engine.dispose()` runs in `finally:` on shutdown (and whenever `with TestClient(app):` exits), preventing leaked PostgreSQL connections. Meanwhile, all 13 route modules intentionally use synchronous `def` so FastAPI runs synchronous SQLAlchemy queries safely inside its worker threadpool without blocking the event loop.

**Follow-up:**  
*Q: "Why create `engine` and `attachment_storage` before `lifespan` in `create_app()`?"*  
*A: "Attaching them to `app.state` in `create_app()` makes them immediately accessible for inspection and dependency overrides in tests, while `lifespan` still disposes the engine cleanly on exit."*

---

### Q42: What are `backend/app/api/deps.py`, `Depends(require_csrf)`, and `Depends(get_db)`?

**Short answer:**  
[backend/app/api/deps.py](../backend/app/api/deps.py) centralizes FastAPI Dependency Injection so routes declare security and DB requirements declaratively without duplicating boilerplate:
- **`Depends(get_db)`** ([backend/app/db/session.py](../backend/app/db/session.py)): Opens a request-scoped SQLAlchemy `Session` (`with session: yield session`) and guarantees cleanup after the response completes.
- **`Depends(get_current_user)`**: Reads the `amvenor_session` cookie, validates the SHA-256 hash in PostgreSQL, and injects the active `User` (or returns `401 unauthorized`).
- **`Depends(require_csrf)`**: Runs `get_current_auth` and verifies the `X-CSRF-Token` header against `auth.session.csrf_token` via constant-time `hmac.compare_digest` (returning `403 csrf_invalid` on mismatch) on every mutating authenticated route.

**Follow-up:**  
*Q: "Why don't `/auth/login` or `/auth/register` use `Depends(require_csrf)`?"*  
*A: "Because the user has no active session or CSRF cookie yet—those endpoints establish the session and issue the `amvenor_csrf` cookie."*

---

## 6. Frontend: Next.js, React & TypeScript

### Q43: How are `.ts` and `.tsx` files separated in the frontend?

**Short answer:**  
- **`frontend/src/lib/`** (17 files) is **100% pure TypeScript (`.ts`)**: HTTP clients, API contracts, currency metadata, and `BigInt` monetary math with zero JSX.
- **`frontend/src/app/`** and **`frontend/src/components/`** are **React TSX (`.tsx`)** (plus `globals.css`) because they render JSX UI components.
- Keeping pure data/math helpers in `.ts` decouples API and precision logic from React rendering.

**Follow-up:**  
*Q: "Could `.ts` files be renamed to `.tsx`?"*  
*A: "TypeScript permits it, but keeping `.ts` for pure logic and `.tsx` for UI immediately signals which modules render markup."*

---

### Q44: Why do interactive pages start with `"use client";`?

**Short answer:**  
Next.js App Router treats files as **React Server Components** by default (no browser state or hooks). Adding `"use client";` marks workspace pages (`transactions/page.tsx`, `import/page.tsx`, etc.) and interactive components (`AppShell`, `AuthProvider`, `ThemeToggle`) as **Client Components** so they can use React hooks (`useState`, `useEffect`), browser APIs (`localStorage`, `URL.createObjectURL`), and client-side same-origin `/api/v1/*` fetching ([ADR-0003](./adr/0003-thin-frontend-same-origin-api.md)). Meanwhile, [frontend/src/app/layout.tsx](../frontend/src/app/layout.tsx), [frontend/src/app/page.tsx](../frontend/src/app/page.tsx), and [frontend/src/components/ui/state-primitives.tsx](../frontend/src/components/ui/state-primitives.tsx) remain Server-compatible.

**Follow-up:**  
*Q: "Does `"use client";` disable initial Server-Side Rendering?"*  
*A: "No—Next.js still pre-renders the initial HTML shell on the server before hydrating it in the browser."*

---

### Q45: What is `app-shell.tsx`, and why use a responsive shell?

**Short answer:**  
[frontend/src/components/layout/app-shell.tsx](../frontend/src/components/layout/app-shell.tsx) (`AppShell`, mounted once in `RootLayout`) provides the persistent outer chrome across all 13 routes: the desktop sidebar (`hidden md:flex` at $\ge 768	ext{px}$), sticky top bar (user badge, base currency, Sign in/out, `ThemeToggle`), `BrandLogo`, and collapsible mobile drawer (`md:hidden`). Centralizing it prevents duplicating navigation layout across pages and adapts cleanly from desktop monitors to phones.

**Follow-up:**  
*Q: "How does `AppShell` highlight the active route?"*  
*A: "It compares `usePathname()` against `item.href`, applying `aria-current='page'` and inverted high-contrast styling to the active link."*

---

### Q46: What is the rounded "N" icon in the bottom-left corner during development?

**Short answer:**  
That badge is the built-in **Next.js DevTools Indicator** injected automatically by `next dev` (Next.js 16 + Turbopack) to inspect route rendering mode, bundler status, and dev errors. It is not part of Amvenor's source code and is stripped automatically in production builds (`npm run build && npm run start`).

**Follow-up:**  
*Q: "Can it be hidden during a dev-mode demo?"*  
*A: "Yes—via its preferences toggle, setting `devIndicators: false` in `frontend/next.config.ts`, or running in production mode."*

---

### Q47: How do Next.js `/api/*` rewrites eliminate CORS in development?

**Short answer:**  
Browsers treat `http://localhost:3000` (Next.js) and `http://127.0.0.1:8000` (FastAPI) as different origins. Instead of enabling complex cross-origin credentials and CORS headers, [frontend/next.config.ts](../frontend/next.config.ts) rewrites `/api/:path*` server-side to `API_BACKEND_URL`, while [frontend/src/lib/api/client.ts](../frontend/src/lib/api/client.ts) (`assertSameOriginApiPath`) guarantees every frontend call uses a relative `/api/` path. This mirrors production (where Nginx/Caddy proxies `/api/*`) with zero CORS configuration ([ADR-0003](./adr/0003-thin-frontend-same-origin-api.md)).

**Follow-up:**  
*Q: "Is a rewrite the same as an HTTP `302` redirect?"*  
*A: "No—a redirect changes the browser's URL/origin to port `8000` and breaks same-origin cookies, whereas a rewrite proxies silently on the server so the browser stays on `localhost:3000`."*

---

### Q48: Why are workspace pages like `transactions/page.tsx` long, and why is `eslint-disable-next-line @next/next/no-img-element` used once?

**Short answer:**  
[frontend/src/app/transactions/page.tsx](../frontend/src/app/transactions/page.tsx) (~1,130 lines) and [frontend/src/app/import/page.tsx](../frontend/src/app/import/page.tsx) (~940 lines) intentionally colocate each workspace's forms, filters, drawers, modals, and strict TypeScript handlers in one self-contained file to avoid prop-drilling fragmentation while keeping shared primitives in `src/components/`.

The single `/* eslint-disable-next-line @next/next/no-img-element */` comment in `transactions/page.tsx` sits above the receipt **Image Preview Modal** because Next.js's `<Image />` optimizer cannot process authenticated in-memory browser `blob:` URLs (`URL.createObjectURL(file.blob)`). Scoping the override to that one line keeps `@next/next/no-img-element` active everywhere else (including `BrandLogo`, which uses `next/image`).

**Follow-up:**  
*Q: "How would you refactor `transactions/page.tsx` as it grows?"*  
*A: "Extract `TransactionForm` (with `SplitEditor`), `TransactionFilters`, `ReceiptsDrawer`, and `ImagePreviewModal` into `frontend/src/components/transactions/`."*

---

## 7. Advanced Modules

### Q49: How do multi-category split transactions work without causing category or balance drift?

**Short answer:**  
Per [ADR-0006](./adr/0006-split-transactions-line-categorization.md) (migration `49fa73acfe1a`), `category_id` lives exclusively on system `income`/`expense` `journal_lines` alongside `memo` and `line_order`. An income or expense entry carries 1 money-account line (`line_order = 0`) and 2–50 system counter-lines (`line_order = 1..N`) whose amounts sum strictly to `amount` (zero-sum invariant). On the frontend, `transactions/page.tsx` computes real-time allocated and remaining totals with `BigInt` minor units (`parseMoneyToMinorUnits`, `formatMinorUnits`) with zero float drift, while CSV export emits one row per split allocation (`is_split`, `split_memo`) so spreadsheet pivots stay exact.

**Follow-up:**  
*Q: "Can two splits in the same transaction share the same category?"*  
*A: "Yes—useful when separating two memoed items under the same category (e.g., two `Groceries` lines with distinct memos)."*

---

### Q50: How does the recurring engine guarantee idempotency and drift-free schedules without Redis or Celery?

**Short answer:**  
Per [ADR-0007](./adr/0007-recurring-transactions-execution-model.md) (migration `6c614c2205af`), `recurring_rules` stores templates and `recurring_occurrences` enforces `UNIQUE (rule_id, scheduled_date)` at the database level so no occurrence can ever post twice. `advance_recurring_date()` in [backend/app/core/dates.py](../backend/app/core/dates.py) anchors monthly/yearly schedules to `start_date.day` with month-end/leap-year clamping (`Jan 31 → Feb 28 → Mar 31`). Execution is strictly explicit via CSRF-protected `POST /process-due` (`SELECT ... FOR UPDATE` row locking, 200-occurrence cap, per-rule nested savepoints), `POST /{id}/post-next`, and `POST /{id}/skip-next`, preserving REST purity on `GET`.

**Follow-up:**  
*Q: "What happens if one rule fails during `POST /process-due` (e.g., an archived account)?"*  
*A: "Each rule runs inside a nested savepoint (`db.begin_nested()`), so valid rules still commit while the failed rule is reported cleanly in `failed_rules`."*

---

### Q51: How does the stateless 3-step CSV importer handle parsing, deduplication, and atomic commits?

**Short answer:**  
[backend/app/services/imports.py](../backend/app/services/imports.py) implements two stateless CSRF-protected endpoints (`POST /api/v1/imports/csv/preview` and `/commit`) capped at `2 MiB` and `1,000` rows:
- Validates UTF-8/BOM encoding and rejects NUL/binary bytes.
- Auto-detects delimiters (`,`, `;`, `	`), 5 date formats (`YYYY-MM-DD`, `DD/MM/YYYY`, `MM/DD/YYYY`, `DD.MM.YYYY`, `DD-MM-YYYY`), and 3 amount layouts (`signed` with optional `invert_sign`, `debit_credit`, and `type_column` for native Amvenor CSV round-trips).
- Parses exact `Decimal` amounts (`.` default, optional `,`), flags both existing ledger duplicates and in-file duplicates via normalized fingerprints, and lets users override missing categories inline on `/import`.
- Commits all selected rows inside **one atomic database transaction** via `stage_manual_transaction()`, rolling back cleanly with row-numbered errors (`Row N: ...`) if any row fails.

**Follow-up:**  
*Q: "How are transfer rows handled during single-account CSV import?"*  
*A: "Transfer rows in `type_column` mode are automatically marked `skipped` with a clear warning because single-account imports lack a destination account."*

---

### Q52: How are receipt attachments secured and kept synchronized across reversal-based transaction edits?

**Short answer:**  
Per [ADR-0008](./adr/0008-receipt-and-file-attachments.md) (migration `3d15e3707eb3`), receipts (up to 5 per transaction, `5 MiB` max each) are validated via magic bytes (`JPEG`, `PNG`, `WebP`, `PDF` only), stored outside `frontend/public` behind `AttachmentStorage` under opaque `{user_id}/{attachment_id}` keys with path-traversal guards, and streamed via `/content` with `Cache-Control: private, no-store`, `X-Content-Type-Options: nosniff`, and `Content-Security-Policy: default-src 'none'; sandbox`.

- **Edit carry-over:** When `PUT /api/v1/transactions/{id}` posts a reversal + superseding entry, it atomically re-links `transaction_attachments.journal_entry_id` to the new entry without duplicating blobs.
- **Deletion & GDPR:** Logical transaction deletion deletes attachment rows and removes blobs post-commit; full user erasure invokes `storage.delete_prefix(str(user_id))`.

**Follow-up:**  
*Q: "How are monthly budgets rolled up across parent and child categories without double-counting?"*  
*A: "In `backend/app/services/budget.py`, a parent category budget sums direct spending plus all direct child subcategories, while the monthly summary excludes child budgets whose parent is also budgeted so totals never double-count."*

---

## 8. Security

### Q53: Why opaque database-backed sessions instead of stateless JWTs?

**Short answer:**  
Per [ADR-0004](./adr/0004-session-auth-and-csrf.md), Amvenor uses **opaque 32-byte random session tokens** (`secrets.token_urlsafe(32)`) whose **SHA-256 hashes** live in PostgreSQL `user_sessions`, delivered in `HttpOnly`, `SameSite=Lax` cookies (`Secure=True` enforced in production), alongside Argon2id password hashing and constant-time dummy-hash verification (`get_dummy_password_hash`) against email enumeration.

| Aspect | Stateless JWT | Opaque DB Sessions (Amvenor, `ADR-0004`) |
| :--- | :--- | :--- |
| **Instant Logout Revocation** | Requires Redis blacklist or short TTL + refresh tokens | Immediate (`session.revoked_at = now()`) |
| **XSS Token Theft** | High risk if stored in `localStorage` | Protected in `HttpOnly` cookie (unreadable by JS) |
| **DB Leak Exposure** | Signing key leak compromises all tokens | Only `SHA-256(token)` is stored—non-replayable |
| **Extra Infrastructure** | Blacklist store / token rotation | Zero extra infra—runs on existing PostgreSQL |

**Follow-up:**  
*Q: "Doesn't checking `user_sessions` on every request cause heavy DB writes?"*  
*A: "Reads hit a unique index on `token_hash`, and `last_seen_at` writes are throttled to once every 5 minutes (`LAST_SEEN_UPDATE_INTERVAL` in `services/auth.py`)."*

---

### Q54: What does CSRF-aware mean, and how is CSRF protection enforced across JSON and multipart uploads?

**Short answer:**  
Because browsers automatically attach `amvenor_session` cookies on cross-site requests, every state-changing endpoint requires a per-session CSRF token (`ADR-0004`). On login/register, FastAPI sets `amvenor_csrf` (`httponly=False`, `SameSite=Lax`). Our **CSRF-aware** frontend client ([frontend/src/lib/api/client.ts](../frontend/src/lib/api/client.ts)) automatically reads `amvenor_csrf` and injects the **`X-CSRF-Token`** header on every unsafe method (`POST`, `PUT`, `PATCH`, `DELETE`)—including `multipart/form-data` uploads via `apiPostForm` without clobbering the multipart boundary. On the server, `Depends(require_csrf)` compares the header against `auth.session.csrf_token` via `hmac.compare_digest`.

**Follow-up:**  
*Q: "Why not rely solely on `SameSite=Lax`?"*  
*A: "`SameSite=Lax` is solid defense-in-depth, while explicit per-session `X-CSRF-Token` verification adds an independent second barrier protecting against same-site subdomain threats and browser edge cases."*

---

## 9. Testing, Tooling, Releases & CI/CD

### Q55: What do all backend and frontend setup, linting, formatting, and PEP 8 commands do?

**Short answer:**  
Every command in `README.md` invokes one of five CLI utilities (`docker compose`, `uv`, `alembic`, `uvicorn`, `npm`) enforcing reproducible dependencies and strict quality gates:

| Scope | Command | Purpose |
| :--- | :--- | :--- |
| **Infra** | `docker compose up -d` | Starts health-checked PostgreSQL 19 (`compose.yaml`) detached on `127.0.0.1:5432`. |
| **Backend** | `uv sync` | Syncs `backend/.venv` (Python 3.14) to `pyproject.toml` + `uv.lock`. |
| **Backend** | `uv run alembic upgrade head` / `alembic check` | Applies all 7 migrations / verifies zero schema drift against `Base.metadata`. |
| **Backend** | `uv run uvicorn app.main:app --reload` | Launches `app` from `backend/app/main.py` with dev auto-reload. |
| **Backend** | `uv run ruff check .` / `ruff format --check .` | **Linter** (PEP 8 `E`, Pyflakes `F`, isort `I`, pyupgrade `UP`, bugbear `B`) vs. **Formatter** (88-char lines, quotes, spacing). |
| **Backend** | `uv run mypy app tests alembic/env.py` | Runs strict static type checking (`strict = true`, `pydantic.mypy`). |
| **Backend** | `uv run pytest` | Runs all 81 unit & PostgreSQL integration tests (`-m "not integration"` or `-m integration`). |
| **Frontend** | `npm run lint` / `format:check` | ESLint 10 (`eslint-config-next` + TS + React Hooks v7) and Prettier formatting check. |
| **Frontend** | `npm run typecheck` / `build` | `next typegen && tsc --noEmit` (strict TS) and full Turbopack production build. |

**Follow-up:**  
*Q: "Why warn Windows users never to run commands under `/mnt/c/` in WSL 2?"*  
*A: "Accessing NTFS over WSL 2's 9P bridge drastically slows `npm install`, `uv sync`, and file watchers and can introduce CRLF/permission issues."*

---

### Q56: How is Amvenor configured for development, debug, and production modes?

**Short answer:**  
Root `.env` controls runtime behavior via fail-fast `Settings` ([backend/app/core/config.py](../backend/app/core/config.py)):

| Setting / Step | Development | Debug (Dev) | Production |
| :--- | :--- | :--- | :--- |
| `APP_ENV` / `LOG_LEVEL` | `development` / `INFO` | `development` / `DEBUG` | `production` / `INFO` or `WARNING` |
| `DB_ECHO` | `false` | `true` (SQL query logs) | **`false` (enforced; `true` fails startup)** |
| `SESSION_COOKIE_SECURE` | `false` (local HTTP) | `false` | **`true` (enforced; `false` fails startup)** |
| OpenAPI `/docs`, `/redoc` | Enabled | Enabled | **Disabled (`None`)** |
| Servers | `uvicorn --reload` + `npm run dev` | Same / IDE debugger | Multi-worker `uvicorn` + `next build && next start` behind reverse proxy |

**Follow-up:**  
*Q: "Why fail fast at startup instead of logging a warning for insecure production settings?"*  
*A: "Crashing immediately prevents accidentally serving financial traffic with `Secure=False` cookies or verbose SQL logs."*

---

### Q57: Why is there no `requirements.txt`, and how are backend and frontend dependencies locked?

**Short answer:**  
Modern Python (`PEP 621`) and Node.js separate human-edited **manifests** from machine-generated **lockfiles**:
- **Backend:** [backend/pyproject.toml](../backend/pyproject.toml) (8 runtime dependencies + 4 `[dependency-groups].dev` tools) + `backend/uv.lock`.
- **Frontend:** [frontend/package.json](../frontend/package.json) (`dependencies` vs. `devDependencies`) + `frontend/package-lock.json`.
Committing lockfiles guarantees 100% deterministic, reproducible environments across machines.

**Follow-up:**  
*Q: "Should lockfiles always be committed to Git?"*  
*A: "Yes for applications, so every developer and deployment installs the exact tested dependency graph."*

---

### Q58: Why split unit vs. integration tests, how does `clean_integration_db: Engine` work, and how is `mypy --strict` configured?

**Short answer:**  
- **Unit vs. Integration split:** Pure-Python unit tests (`test_money.py`, `test_dates.py`, `test_imports_unit.py`, `test_attachments_unit.py`, etc.) run in milliseconds without Docker, while PostgreSQL integration tests (`test_*_integration.py`, marked `@pytest.mark.integration`) verify real SQL constraints, `DEFERRABLE` FKs, `FOR UPDATE` locks, HTTP cookies/CSRF, and zero-sum ledger invariants against `POSTGRES_TEST_DB`.
- **`clean_integration_db: Engine` fixture ([backend/tests/conftest.py](../backend/tests/conftest.py)):** Works via pytest Dependency Injection (just like FastAPI's `Depends`). Declaring it as a parameter triggers setup/teardown automatically—refusing to run if `POSTGRES_TEST_DB == POSTGRES_DB`, upgrading Alembic to `head`, truncating all 12 tables with `RESTART IDENTITY CASCADE`, and wiping the temporary attachment directory around every test.
- **`mypy --strict` ([backend/pyproject.toml](../backend/pyproject.toml)):** Unlike lenient default `mypy`, `strict = true` forbids untyped functions (`disallow_untyped_defs`), bare generics (`disallow_any_generics`), and returning `Any` (`warn_return_any`), with zero runtime overhead in production.

**Follow-up:**  
*Q: "Why truncate all 12 tables instead of wrapping each test in a rolled-back transaction?"*  
*A: "Services issue real `db.commit()` calls and nested savepoints, and `DEFERRABLE INITIALLY DEFERRED` constraints only fire on real `COMMIT`—truncation tests authentic commit/rollback behavior."*

---

### Q59: Why do only 5 integration test files assert `schema_version` (`"1.5"`)?

**Short answer:**  
Only tests invoking `GET /api/v1/export/data.json` (`test_export_integration.py`, `test_budgets_integration.py`, `test_recurring_integration.py`, `test_goals_integration.py`, `test_attachments_integration.py`) check `schema_version`. Keeping the literal `"1.5"` in `test_export_integration.py` serves as an explicit contract regression test, while future refactors can import a shared `EXPORT_SCHEMA_VERSION` constant in the other 4 domain tests to avoid manual search-and-replace bumps.

**Follow-up:**  
*Q: "What is the risk of importing the constant everywhere including `test_export_integration.py`?"*  
*A: "If every test imports the constant, bumping it accidentally wouldn't break any contract assertion—keeping the literal in one dedicated export test avoids that blind spot."*

---

### Q60: How do Semantic Versioning (`v0.1.0` → `v1.0.0`), `CHANGELOG.md`, and CI/CD fit into Amvenor?

**Short answer:**  
- **Semantic Versioning 2.0.0 (`MAJOR.MINOR.PATCH`):** `MAJOR` signals breaking changes or the first stabilized `v1.0.0` release; `MINOR` adds backward-compatible features (`v0.1.0` MVP → `v0.2.0` Phase 9 → `v0.3.0` Phase 10); `PATCH` ships backward-compatible fixes only.
- **[CHANGELOG.md](../CHANGELOG.md):** Follows **Keep a Changelog 1.1.0** (`Added`, `Changed`, `Fixed`), summarizing release milestones for human readers rather than exposing noisy raw `git log` history.
- **CI/CD:** No `.github/workflows/` pipeline is active yet—all quality checks currently run locally via scripted commands (`ruff`, `mypy`, `pytest`, `eslint`, `typecheck`, `format:check`, `next build`). Because every check is deterministic and PostgreSQL 19 runs cleanly as a Docker service container, adding a GitHub Actions CI workflow is a drop-in next step.

**Follow-up:**  
*Q: "What does a GitHub Actions workflow need to run Amvenor's backend integration tests?"*  
*A: "A `services: postgres` container (`postgres:19-alpine`) configured with `POSTGRES_TEST_DB=amvenor_test`, mirroring `compose.yaml`."*
