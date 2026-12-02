# ADR-0002: Modular Monolith in a Single Repository

- **Status:** Accepted
- **Date:** 2026-12-02

## Decision

Build AMVENOR as a modular monolith inside a single Git repository (`backend/`, `frontend/`, `docs/`). Add domain modules only when needed and avoid Redis, Celery, or microservices until a concrete requirement justifies the added complexity.

## Rationale

Maximizes development speed, clarity, and maintainability while preserving clean internal module boundaries so the platform can evolve into a multi-user SaaS without premature over-engineering.
