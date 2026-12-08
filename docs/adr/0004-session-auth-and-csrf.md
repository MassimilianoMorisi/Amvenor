# ADR-0004: Database-Backed Sessions, Argon2id Passwords & CSRF Protection

- **Status:** Accepted
- **Date:** 2026-12-08

## Decision

Implement authentication using opaque, database-backed sessions stored in PostgreSQL (`user_sessions`) rather than stateless JWTs. Store only the SHA-256 hash of each high-entropy session token in the database and deliver the raw token in an `HttpOnly`, `SameSite=Lax` cookie (`Secure=True` enforced in `production`).

Hash user passwords with Argon2id (`argon2-cffi`). Identify users and sessions with UUID primary keys, store normalized lowercase emails, and keep `base_currency` nullable at registration until completed during onboarding (editable only while no financial records exist, per `ADR-0001`).

Protect all state-changing authenticated endpoints (`POST`, `PUT`, `PATCH`, `DELETE`) with a per-session CSRF token stored on `user_sessions`, mirrored in a readable `SameSite=Lax` cookie, and verified via the `X-CSRF-Token` request header using constant-time comparison.

## Rationale

Database-backed sessions align with the Redis-free modular monolith (`ADR-0002`) and same-origin `/api` boundary (`ADR-0003`), providing immediate server-side session revocation on logout without JWT revocation infrastructure. Argon2id offers modern password hashing without legacy compatibility issues on Python 3.14.

## Deferred

Email verification, password reset flows, multi-factor authentication (MFA), OAuth/SSO providers, and multi-device session management UI.
