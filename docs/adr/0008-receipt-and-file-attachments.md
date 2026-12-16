# ADR-0008: Transaction Receipt & File Attachments

- **Status:** Accepted
- **Date:** 2026-12-15

## Decision

Support uploading, viewing, downloading, and deleting receipt and document attachments on active manual transactions (`income`, `expense`, `transfer`) while isolating binary storage behind a narrow backend interface and enforcing strict validation and per-user access control.

### 1. Storage Abstraction & Key Layout

- Define a narrow backend `AttachmentStorage` protocol (`put`, `open_stream`, `delete`, `delete_prefix`) so domain services and routers never couple directly to filesystem paths or cloud SDKs.
- Ship `LocalFilesystemStorage` as the default implementation for development and single-node deployments, rooted at a configurable `ATTACHMENTS_STORAGE_DIR` outside `frontend/public` and never exposed as static files. Future SaaS deployments can plug in an S3-compatible implementation behind the same protocol without schema or API changes (`ADR-0002`).
- Generate storage keys strictly on the server as `{user_id}/{attachment_id}` with no user-supplied path components, preventing path traversal and filename collisions. Original filenames are sanitized and stored purely as metadata for display and `Content-Disposition` headers.

### 2. Schema (`transaction_attachments`)

Add a user-scoped `transaction_attachments` table in PostgreSQL:

- `id` (`UUID`, primary key)
- `user_id` (`UUID`, `FOREIGN KEY` referencing `users.id` with `ON DELETE CASCADE`, indexed)
- `journal_entry_id` (`UUID`, `FOREIGN KEY` referencing `journal_entries.id` with `DEFERRABLE INITIALLY DEFERRED`, indexed)
- `original_filename` (`VARCHAR(255)`, non-blank)
- `content_type` (`VARCHAR(100)`, constrained to allowed MIME types)
- `size_bytes` (`INTEGER`, `CHECK (size_bytes > 0)`)
- `sha256_hex` (`VARCHAR(64)`, `CHECK (length(sha256_hex) = 64)`)
- `storage_key` (`VARCHAR(255)`, unique, non-blank)
- `created_at` (`TIMESTAMPTZ`, default `now()`)

### 3. Validation, Limits & Private Authenticated Streaming

- **Allowed media types:** `image/jpeg`, `image/png`, `image/webp`, and `application/pdf`. File type is verified by inspecting leading **magic bytes** (and container signatures for WebP), never trusting the client-supplied `Content-Type` or filename extension. Active document formats such as `image/svg+xml` and `text/html` are explicitly rejected to prevent stored XSS.
- **Bounded limits:** Maximum `5 MiB` per attachment (read in bounded chunks; returns `413 file_too_large`) and maximum `5` attachments per transaction (returns `409 max_attachments_reached`).
- **Same-origin authenticated delivery (`ADR-0003`, `ADR-0004`):**
  - Uploads (`POST /api/v1/transactions/{transaction_id}/attachments`) and deletions (`DELETE /api/v1/transactions/{transaction_id}/attachments/{attachment_id}`) require an authenticated session and valid `X-CSRF-Token`.
  - Binary retrieval (`GET /api/v1/transactions/{transaction_id}/attachments/{attachment_id}/content`) verifies session authentication and strict `user_id` ownership, streams bytes with `Cache-Control: private, no-store`, `X-Content-Type-Options: nosniff`, `Content-Security-Policy: default-src 'none'; sandbox`, and a sanitized `Content-Disposition` (`inline` by default, or `attachment` when `?download=true`).

### 4. Lifecycle with Immutable Ledger & GDPR Erasure

- **Transaction edits (`PUT /api/v1/transactions/{id}`):** Because edits post a reversal and a superseding `journal_entry` (`ADR-0005`), `update_transaction` atomically re-links `transaction_attachments.journal_entry_id` from the original entry to the replacement entry inside the same database transaction so receipts stay attached without duplicating stored blobs.
- **Transaction logical deletion (`DELETE /api/v1/transactions/{id}`):** Reversal entries preserve immutable accounting history while associated `transaction_attachments` rows are deleted in the same transaction and their blobs are cleaned up immediately after commit so unreferenced files do not accumulate.
- **Explicit attachment deletion & rollback safety:** On upload, if the database commit fails after writing a blob, the service performs best-effort deletion of the newly written blob. On delete, blob removal runs after the database commit succeeds (logging any cleanup failure without rolling back the metadata deletion).
- **GDPR user erasure:** Hard-deleting a `users` row cascades `transaction_attachments` metadata automatically; the user-erasure workflow invokes `storage.delete_prefix(str(user_id))` to remove all binary objects owned by that user.
- **Full JSON export:** Bump `GET /api/v1/export/data.json` to `schema_version: "1.5"`, including attachment metadata (`id`, `journal_entry_id`, `original_filename`, `content_type`, `size_bytes`, `sha256_hex`, `created_at`) without embedding raw binary payloads.

## Rationale

Centralizing validation, ownership checks, and streaming behind FastAPI preserves the thin-frontend same-origin boundary (`ADR-0003`) and avoids introducing external object-storage infrastructure during local development (`ADR-0002`). Magic-byte verification, server-generated keys, and sandboxed response headers mitigate the highest-severity file-upload risks (path traversal, MIME spoofing, and stored XSS). Re-linking attachments on transaction edit keeps the UX seamless while leaving the append-only double-entry ledger untouched (`ADR-0005`).

## Deferred

S3/R2 cloud storage adapter implementation, automatic image re-encoding/thumbnail generation, antivirus scanning pipelines, and OCR/AI receipt parsing (planned for Phase 12).
