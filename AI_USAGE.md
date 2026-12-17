# AI Usage & Authorship Declaration

**Project:** Amvenor — All-in-One Personal Financial Operating System  
**Author:** Massimiliano Morisi  
**Role:** Solo Developer / Full-Stack Developer  
**Release:** `v1.0.0`

---

## 1. Formal Declaration Statement

I formally declare that Generative AI tools were used as a development and technical writing aid during the design, implementation, testing, and documentation of **Amvenor**. All AI-assisted output was treated strictly as collaborative support under direct human review, testing, and verification.

---

## 2. AI Tools Used & Scope

- **Google Gemini (Primary Tool):** Used as the main engineering collaborator throughout the development lifecycle—supporting architectural trade-off evaluation, boilerplate scaffolding (FastAPI routers, Pydantic schemas, SQLAlchemy models, Alembic migrations, Next.js/React/TypeScript workspaces), debugging, test-case design, code reviews, and technical documentation structuring (`README.md`, `docs/QAs.md`, `CHANGELOG.md`, and presentation materials).
- **ChatGPT (Early-Stage Brainstorming Only):** Used briefly at project inception for high-level conceptual brainstorming and initial scope exploration.
- **Claude (Early-Stage Design Only):** Used briefly during initial architectural planning before transitioning the full implementation and iteration workflow to Gemini.

---

## 3. Original Authorship & Core Ownership

While Generative AI assisted in refining architectural details, schema drafts, and implementation patterns, the core direction, engineering standards, and ownership of **Amvenor** remain the original work of **Massimiliano Morisi**:

1. **Product Vision, Goals & Domain Direction:** The core product concept, final objectives, functional roadmap (Phases 0–12), feature priorities, and user-facing workflows—combining a clean consumer interface with an immutable double-entry accounting engine—were defined and steered by me.
2. **Engineering Standards, Code Style & Architectural Decisions:** I established and enforced the project's technical constraints, strict codebase-wide static typing conventions (`mypy --strict`, strict TypeScript, zero `Any` escape hatches), modular monolith boundaries (`ADR-0001`–`ADR-0008`), repository organization, Conventional Commits workflow, and Semantic Versioning strategy.
3. **Implementation Ownership & Integration:** I drove the hands-on integration across the full stack (PostgreSQL 19, FastAPI, SQLAlchemy/Alembic, Next.js/React/TypeScript), configuring local/WSL 2 environments, executing migrations, resolving runtime/type issues, and iteratively refining every module until all quality gates passed.

---

## 4. Human-in-the-Loop, Verification & Full Responsibility

I personally reviewed, tested, and verified all code, database migrations, security boundaries, and documentation committed to this repository:

- **Functional Verification:** Verified end-to-end user journeys in the browser and through **81 automated unit and PostgreSQL integration tests** (`uv run pytest`) against an isolated test database (`POSTGRES_TEST_DB`), asserting double-entry zero-sum invariants, split rounding, budget rollups, recurring idempotency, goal withdrawal locks, CSV import rollbacks, and attachment lifecycles.
- **Static Analysis & Build Verification:** Verified every release against `ruff check`, `ruff format --check`, `mypy --strict`, `alembic check`, `eslint`, `next typegen && tsc --noEmit`, `prettier --check`, and `next build`.
- **Security Verification:** Personally verified Argon2id password hashing, opaque SHA-256 `HttpOnly` session cookies, per-session double-submit CSRF protection (`hmac.compare_digest`), strict `user_id` tenant isolation, CSV formula-injection neutralization, magic-byte file verification, and sandboxed receipt streaming (`Content-Security-Policy: default-src 'none'; sandbox`).
- **Full Accountability:** I assume complete personal responsibility for the entire codebase and can explain, trace, and justify every architectural decision, database constraint, API contract, and implementation detail in this repository.

---

## 5. Prior Project Disclosure

This project was developed entirely from scratch for this release and does not build upon any prior academic or commercial codebase.
