# AMVENOR

> _Your entire financial life, beautifully organized._

AMVENOR is a personal financial platform designed as an **All-in-One Financial Operating System**. It starts as a reliable tool for personal daily use and is architected from day one to evolve into a multi-user SaaS without rewriting its core data model, security boundaries, or financial engine.

- [Project Blueprint](./docs/blueprint.md)
- [Architecture Decision Records (ADRs)](./docs/adr/)

## Tech Stack

- **Backend:** Python 3.14 (`uv`), FastAPI, SQLAlchemy 2.x, Pydantic, Alembic
- **Frontend:** Next.js, React, TypeScript, Tailwind CSS (`npm`, Node.js 26 LTS)
- **Database:** PostgreSQL 19 (via Docker Compose in development)

## Repository Structure

```text
amvenor/
├── compose.yaml        # Local PostgreSQL service
├── .env.example        # Environment variable template
├── backend/
│   ├── alembic/        # Alembic migration environment and versioned scripts
│   ├── alembic.ini     # Alembic CLI configuration (URL loaded from Settings)
│   ├── app/            # FastAPI application (core config, logging, errors, db, API v1)
│   ├── tests/          # Automated pytest unit and PostgreSQL integration suite
│   ├── pyproject.toml  # Python dependencies and Ruff/mypy/pytest configuration
│   └── uv.lock         # Locked dependency tree
├── frontend/
│   ├── src/
│   │   ├── app/        # Next.js App Router pages, layout, and global styles
│   │   ├── components/ # Responsive layout shell and UI state primitives
│   │   └── lib/api/    # Typed same-origin /api fetch client
│   ├── next.config.ts  # Next.js configuration and development /api rewrite
│   ├── package.json    # Frontend dependencies and quality check scripts
│   └── tsconfig.json   # Strict TypeScript compiler configuration
└── docs/
    ├── blueprint.md    # Product scope, architecture, and risks
    └── adr/            # Architecture Decision Records
```

## Prerequisites

- **Git** (configured with SSH authentication for GitHub)
- **Docker & Docker Compose**
  - _Windows:_ WSL 2 (Ubuntu) + Docker Desktop with WSL integration enabled
  - _Linux:_ Docker Engine + Docker Compose plugin
- **Python 3.14** managed via [`uv`](https://docs.astral.sh/uv/)
- **Node.js 26 LTS** & `npm`

## Local Setup

> **Windows users:** Always clone and run all commands inside the WSL 2 Linux filesystem (e.g. `~/projects/amvenor`), never under `C:\` (`/mnt/c/`).

1. **Clone the repository:**

   ```bash
   git clone git@github.com:MassimilianoMorisi/amvenor.git
   cd amvenor
   ```

2. **Create your local environment file:**

   ```bash
   cp .env.example .env
   ```

   Open `.env` and replace `POSTGRES_PASSWORD` with a local development password (avoid unquoted `$` characters so Docker Compose and Python parse it identically).

3. **Start PostgreSQL:**

   ```bash
   docker compose up -d
   docker compose ps
   ```

   Wait until the `db` service shows `(healthy)`, then optionally verify connectivity:

   ```bash
   docker compose exec db psql -U amvenor -d amvenor_dev -c "SELECT version();"
   ```

   Create the isolated test database once (matching `POSTGRES_TEST_DB` in `.env`, default `amvenor_test`) so automated integration tests never touch `amvenor_dev`:

   ```bash
   docker compose exec db sh -c 'psql -U "$POSTGRES_USER" -d postgres -c "CREATE DATABASE amvenor_test;"'
   ```

   To stop the database without losing data, run `docker compose down`. Use `docker compose down -v` only if you intentionally want to wipe the local database volume.

4. **Install backend dependencies, run migrations, and start the API:**

   ```bash
   cd backend
   uv sync
   uv run alembic upgrade head
   uv run uvicorn app.main:app --reload
   ```

   Verify the API and database readiness:

   ```bash
   curl http://127.0.0.1:8000/api/v1/health
   curl http://127.0.0.1:8000/api/v1/health/ready
   ```

   Interactive OpenAPI docs are available at `http://127.0.0.1:8000/docs` in non-production environments.

5. **Install frontend dependencies and run the web app:**

   In a separate terminal from the repository root:

   ```bash
   cd frontend
   npm install
   npm run dev
   ```

   Open `http://localhost:3000`. API requests to `/api/*` are forwarded to `API_BACKEND_URL` (default `http://127.0.0.1:8000`) via Next.js rewrites.

## Database Migrations

Run from inside `backend/` (with PostgreSQL running):

```bash
uv run alembic current
uv run alembic upgrade head
uv run alembic check
```

## Backend Quality Checks

Run from inside `backend/`:

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy app tests alembic/env.py
uv run pytest
```

`uv run pytest` executes both unit tests and PostgreSQL integration tests against `POSTGRES_TEST_DB`. To run only one group:

```bash
uv run pytest -m "not integration"
uv run pytest -m integration
```

## Frontend Quality Checks

Run from inside `frontend/`:

```bash
npm run lint
npm run typecheck
npm run format:check
npm run build
```

## Git Workflow

- **`main`** holds stable releases only; never commit directly to it after initial setup.
- **`develop`** is the integration branch.
- Create short-lived branches from `develop` (`feature/*`, `fix/*`, `refactor/*`, `docs/*`) and merge back when done.
- Follow [Conventional Commits](https://www.conventionalcommits.org/) in English (`<type>(<scope>): <description>`), e.g. `feat(transactions): implement transaction creation`.
