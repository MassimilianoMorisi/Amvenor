# ADR-0003: Thin Frontend & Same-Origin `/api` Boundary

- **Status:** Accepted
- **Date:** 2026-12-02

## Decision

FastAPI is the sole source of business logic, validation, and database access. Next.js stays thin and never connects directly to PostgreSQL. The browser sends API requests to `/api` on the same origin (forwarded via Next.js rewrites in development and a reverse proxy in production). Authentication uses `HttpOnly` cookies with CSRF protection, and private MVP data is fetched client-side.

## Rationale

Eliminates CORS configuration complexity, keeps all financial rules centralized in one codebase, and avoids splitting backend responsibilities between Python and Node.js.
