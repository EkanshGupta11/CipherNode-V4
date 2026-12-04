# CipherDB P1.2.1 application access boundary — test report

**Status:** experimental prototype evidence on Windows only. CipherDB remains experimental and not production-ready. No authentication, FastAPI host, React client, Device Node, Agent Forge, or vector search is implemented.

## Baseline and environment

- Starting commit: `c4d7ead` on `main` (clean working tree before edits).
- Host OS: Windows 11 (`Windows-11-10.0.26300-SP0`), AMD64.
- Python: `Python 3.14.10` (standard library only; zero added dependencies).
- macOS ARM64: **NOT RUN**.
- Linux: **NOT RUN**.
- GitHub Actions Windows runner: **NOT RUN** locally (runs on push/PR).

## Implemented changes

- Hardened [prototypes/cipherdb-p1-1/cipherdb.py](../../prototypes/cipherdb-p1-1/cipherdb.py) with:
  - `IdempotencyScope` (`organization`, `workspace`, `principal`, `operation_type`, `key`), canonical `intended_ops` digesting across `insert`/`update`/`delete`, WAL persistence and strict `_recover()` validation, and deterministic FIFO bounded retention (`max_idempotency_entries`) with bounded evicted-key tombstones (`IdempotencyExpired`).
  - `TrustedContextIssuer`, `DbAccessContext`, `CipherDBClient`, `ScopedSession`, and `ScopedTransaction` (`CONTRACT_VERSION = 1`), keeping legacy `CipherDB.authenticated_session` isolated on `CipherDB` as test-only.
  - Monotonic deadlines (`DeadlineExceeded`), cooperative `CancellationToken` (`TransactionCancelled`), pre-WAL commit-lock budget/membership revalidation, non-retraction once WAL durable commit publication begins, and fail-closed `CommitIndeterminate` / `RecoveryRequired` handling.
- Expanded [prototypes/cipherdb-p1-1/tests/test_cipherdb.py](../../prototypes/cipherdb-p1-1/tests/test_cipherdb.py) with `CipherDBAccessBoundaryTests` (9 test methods covering all required P1.2.1 scenarios) while preserving all 32 existing `CipherDBTests`.

## Validation commands and exact outcomes

1. Focused access-boundary suite:
   ```text
   python -m unittest prototypes/cipherdb-p1-1/tests/test_cipherdb.py -k CipherDBAccessBoundaryTests -v
   ```
   Outcome: **9 passed, 0 failed** (`0.355s`).

2. Complete Windows prototype suite:
   ```text
   python -m unittest discover -s prototypes/cipherdb-p1-1/tests -v
   ```
   Outcome: **41 passed, 0 failed** (`7.972s`; 32 `CipherDBTests` + 9 `CipherDBAccessBoundaryTests`).

3. Bytecode compile check:
   ```text
   python -m py_compile prototypes/cipherdb-p1-1/cipherdb.py prototypes/cipherdb-p1-1/bench.py prototypes/cipherdb-p1-1/tests/test_cipherdb.py
   ```
   Outcome: **passed** (exit code 0).

4. Whitespace / diff check:
   ```text
   git diff --check
   ```
   Outcome: **passed** (exit code 0; line-ending notice only).

## Covered vs. unverified scope

- **Covered on Windows (Python 3.14.10):**
  - Identical idempotency keys across two tenants (`org-a` vs. `org-b`) without collision or receipt sharing.
  - Same tenant/key with changed `insert`/`update`/`delete` payloads raising `ConstraintViolation`.
  - Same tenant with different principals and different `operation_type` values staying isolated.
  - Restart/reopen idempotency replay (`insert`, `update`, `delete`), deterministic FIFO bounded retention across restart, and explicit `IdempotencyExpired` on evicted keys.
  - Concurrent duplicate requests (4 threads receiving identical receipt, 1 durable row) and concurrent conflicting payload race.
  - Expired context/transaction deadlines, including deadline expiry while blocked on commit lock (zero WAL writes, handle stays open).
  - Cancellation before commit (including while blocked on commit lock) and non-retraction once commit marker publication begins.
  - Uncertain commit (`commit_marker_write` partial `ENOSPC` and `commit_marker_flush` `EIO`) raising `CommitIndeterminate`, dropping `health_state()["open"]` to `False` (`recovery_required`), rejecting further operations with `RecoveryRequired`, and deterministic reopen recovery.
  - Rejection of forged/unsealed/foreign-issuer `DbAccessContext`, unsupported `contract_version`, invalid scope delimiters/fields, `allowed_operations`/`allowed_tables` violations, runtime `membership_verifier` revocation, malformed/unscoped WAL idempotency frames, and two-tenant colliding-key isolation.
- **NOT RUN / Incomplete:**
  - macOS ARM64 and Linux native runs.
  - Production authentication, password hashing, opaque sessions, RBAC, FastAPI HTTP server, React web client, Device Node, and end-to-end two-tenant HTTP/browser tests (subsequent P1.2 tasks).
  - Power-loss durability, encryption at rest, and WAL compaction/checkpointing.
