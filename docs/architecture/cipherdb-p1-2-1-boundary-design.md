# CipherDB P1.2.1 application access boundary — design

**Status:** experimental boundary hardening implemented in `prototypes/cipherdb-p1-1/cipherdb.py`. CipherDB remains experimental and disposable; no production readiness, authentication service, FastAPI server, React client, Device Node, Agent Forge, or vector search is implemented here. `I-01`, `DB-01`, `DB-02`, `ORG-01`, `I-02`, and `AF-01`..`AF-06` remain preserved unchanged.

## Approved P1.2 direction (context)

P1.2 proceeds with one in-process CipherDB owner inside one central headless Python/FastAPI modular monolith, React + TypeScript browser client, opaque server-side sessions with secure `HttpOnly` cookies, local one-time Admin bootstrap, and organization/workspace RBAC. P1.2.1 hardens only the CipherDB application access boundary ahead of identity and FastAPI implementation.

## A. Tenant/principal-scoped idempotency

- **Scope key (`IdempotencyScope`):** `(organization, workspace, principal, operation_type, key)`. All five components are required, bounded, non-empty strings without `\x1f`.
- **Canonical payload digest:** SHA-256 over canonical JSON of `{"op": operation_type, "ops": intended_ops}` where `intended_ops` records ordered `insert`, `update`, and `delete` intents.
- **Replay vs. conflict:**
  - Same scope + same key + same digest replays the durable `CommitReceipt` (`sequence`, `durability`, `catalog_version`) across live execution, concurrent duplicate requests, and WAL restart/recovery.
  - Same scope + same key + different digest raises `ConstraintViolation`.
  - Different tenants, workspaces, principals, or `operation_type` values never share receipts or collide.
- **Persistence & recovery:** Each idempotent `OPS` frame serializes `IdempotencyScope` as canonical versioned JSON (`{"v":1,"org":...,"ws":...,"principal":...,"op":...,"key":...}`). `_recover()` validates that schema on every non-null idempotency field and fails closed with `CorruptStore` on malformed or unscoped values.
- **Bounded retention:** `CipherDB(..., max_idempotency_entries=10_000)` bounds retained idempotency entries in commit-sequence FIFO order. Because `_recover()` replays committed transactions in commit sequence order, eviction is deterministic across restarts. Evicted keys increment `idempotency_evicted_count`, advance `idempotency_evicted_before_sequence`, and record a SHA-256 scope hash in a bounded tombstone ring (`max(max_idempotency_entries * 4, 64)`). Retrying a recently evicted key raises `IdempotencyExpired` (a `Conflict` subclass) instead of silently re-executing.

## B. Trusted scoped access interface

- **Narrow application contract:**
  - `TrustedContextIssuer.mint(...) -> DbAccessContext`: mints a frozen context containing `principal`, `session_id`, `organization`, `workspace`, `membership_revision`, `allowed_operations`, `allowed_tables`, `correlation_id`, `deadline_monotonic`, optional `CancellationToken`, and an HMAC-SHA256 `_seal` keyed by an in-process per-issuer secret.
  - `CipherDBClient(db, issuer, *, membership_verifier=None)`: exposes only `open(context, contract_version=CONTRACT_VERSION) -> ScopedSession` and safe `health_state()` (no paths, credentials, rows, `authenticated_session`, schema migration, or raw `CipherDB` access).
  - `ScopedSession`: exposes read-only `context` and `begin(*, deadline_monotonic=None, cancellation=None, idempotency_key=None, operation_type=None) -> ScopedTransaction`. `idempotency_key` and `operation_type` must be supplied together.
  - `ScopedTransaction`: exposes `get`, `query`, `insert`, `update`, `delete`, `commit`, and `abort`, enforcing `allowed_operations`, `allowed_tables`, and `membership_verifier` (at `open`, `begin`, and inside the commit lock before WAL writes).
- **Test-only hook isolation:** `CipherDB.authenticated_session` remains strictly on `CipherDB` as a documented legacy P1.1 test hook for existing prototype tests and `bench.py`; it is absent from `CipherDBClient` and `ScopedSession`.
- **In-process encapsulation disclaimer:** Python in-process encapsulation (`_seal`, `_db`, frozen dataclasses) prevents accidental scope selection or bypass by modular repositories and route handlers, **not** malicious arbitrary code execution in the same Python interpreter process. Untrusted code must never execute in the central platform process.

## C. Monotonic deadlines and cancellation

- **Deadlines:** `DbAccessContext.deadline_monotonic` and optional per-transaction `deadline_monotonic` use `time.monotonic()`. Transaction deadlines are clamped (`min(context_deadline, tx_deadline)`) so a transaction cannot extend its context budget.
- **Cancellation:** `CancellationToken` is thread-safe and composed across context and transaction tokens (`_CombinedCancellation`).
- **Pre-commit vs. durable commit publication:**
  - `open()`, `begin()`, every operation, `commit()` entry, and post-lock pre-WAL check verify deadlines and cancellation. Expiration or cancellation before `_append(OPS, ...)` marks the transaction closed, writes zero WAL bytes, keeps `CipherDB.state == "open"`, and raises `DeadlineExceeded` or `TransactionCancelled`.
  - Once durable commit publication begins (`_append(OPS, ...)`), cooperative cancellation does not retract a durable commit. Any `OSError` during `operation_write`/`operation_flush` raises `StorageFailure` (`recovery_required`), and any `OSError` during `commit_marker_write`/`commit_marker_flush` raises `CommitIndeterminate` (`recovery_required`), never claiming success or rollback on an uncertain commit.

## Platform and acceptance status

- Validated on Windows 11 AMD64 (`Python 3.14.10`) only.
- **macOS ARM64: NOT RUN.**
- **Linux: NOT RUN.**
- Browser, FastAPI, authentication, and Device Node integrations remain **NOT RUN**.
