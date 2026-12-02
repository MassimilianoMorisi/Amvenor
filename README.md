# AMVENOR

> *Your entire financial life, beautifully organized.*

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
├── .editorconfig       # Basic editor formatting rules
├── .gitattributes      # Line-ending normalization (LF)
├── .gitignore          # Ignored files and local secrets
├── README.md
└── docs/
    ├── blueprint.md    # Product scope, architecture, and risks
    └── adr/            # Architecture Decision Records
```

**Planned modules (added on demand):**
- `backend/` *(Phases 3–4)* — FastAPI application (`app/`), Alembic database migrations (`alembic/`), and `pytest` test suite (`tests/`).
- `frontend/` *(Phase 5)* — Next.js application.

## Prerequisites

- **Git** (configured with SSH authentication for GitHub)
- **Docker & Docker Compose**
  - *Windows:* WSL 2 (Ubuntu) + Docker Desktop with WSL integration enabled
  - *Linux:* Docker Engine + Docker Compose plugin
- **Python 3.14** managed via [`uv`](https://docs.astral.sh/uv/)
- **Node.js 26 LTS** & `npm`

## Local Setup

> **Windows users:** Always clone and run all commands inside the WSL 2 Linux filesystem (e.g. `~/projects/amvenor`), never under `C:\` (`/mnt/c/`).

1. **Clone the repository:**

   ```bash
   git clone git@github.com:MassimilianoMorisi/Amvenor.git
   cd amvenor
   ```

2. **Create your local environment file:**

   ```bash
   cp .env.example .env
   ```

   Open `.env` and replace `POSTGRES_PASSWORD` with a local development password.

3. **Start PostgreSQL:**

   ```bash
   docker compose up -d
   ```

4. **Verify the database is healthy and reachable:**

   ```bash
   docker compose ps
   ```

   Wait until the `db` service shows `(healthy)`, then run a test query (adjust `amvenor` and `amvenor_dev` if you changed them in `.env`):

   ```bash
   docker compose exec db psql -U amvenor -d amvenor_dev -c "SELECT version();"
   ```

To stop the database without losing data, run `docker compose down`. Use `docker compose down -v` only if you intentionally want to wipe the local database volume.

## Git Workflow

- **`main`** holds stable releases only; never commit directly to it after initial setup.
- **`develop`** is the integration branch.
- Create short-lived branches from `develop` (`feature/*`, `fix/*`, `refactor/*`, `docs/*`) and merge back when done.
- Follow [Conventional Commits](https://www.conventionalcommits.org/) in English (`<type>(<scope>): <description>`), e.g. `feat(transactions): implement transaction creation`.
