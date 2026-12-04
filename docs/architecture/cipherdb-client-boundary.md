# CipherDB trusted client boundary

**Status:** proposed internal contract for P1.2; no production identity or database client is implemented. This contract is for trusted central server code only.

## Trust path

```text
Untrusted browser request
  → platform session authentication
  → current membership and workspace/resource authorization
  → server-minted immutable DbAccessContext
  → typed CipherDB client/session/transaction
```

Browsers call only the versioned central application API over authenticated HTTPS. They never receive a CipherDB credential, file path, raw engine handle, protocol endpoint, tenant-scoped database token, or database error detail. Device Nodes also use the application capability API and do not open CipherDB.

## Trusted context

The application authentication layer validates the browser session and resolves the principal. An authorization service checks current organization membership, workspace membership, role permissions, requested action, resource ownership, and revocation state. Only after these checks does server code mint an immutable `DbAccessContext` containing:

- authenticated principal identifier and authentication/session reference;
- organization and workspace identifiers derived from current membership;
- authorization/membership revision or equivalent invalidation version;
- approved operation scope and resource/tenant policy reference;
- request/correlation ID, monotonic deadline, and cancellation signal.

Client-supplied organization/workspace fields are selectors, never authority. They must be checked against the authenticated principal on every request. Caller-supplied role claims or device identity alone are insufficient. The context constructor belongs to trusted auth/data-access modules; a Python type or signed token is not itself a security boundary. The data-access layer revalidates the context at transaction entry and prevents direct repositories from accepting untrusted context constructors. CipherDB binds tenant scope to the session/transaction and enforces the scoped key and index boundary as defense in depth.

P1.1.1's `CipherDB.authenticated_session(..., membership_resolver)` is a test hook. A callback supplied by arbitrary application code is not a production identity system, authorization service, or attestation that membership remains current.

## Typed operation contract

The server-only client exposes versioned typed requests, not SQL, arbitrary predicates, paths or raw WAL access:

```text
open(DbAccessContext, contract_version) -> ScopedSession
begin(ScopedSession, deadline, cancellation, idempotency_key?) -> Transaction
get(table, typed_primary_key) -> Optional<TypedRecord>
insert(table, validated_record) -> TypedPrimaryKey
update(table, key, expected_revision, typed_patch) -> NewRevision
delete(table, key, expected_revision) -> DeleteReceipt
query(table, allowlisted_filter, index/order, bounded_limit, cursor?) -> Page<TypedRecord>
commit() -> CommitReceipt(sequence, declared_durability)
abort() -> Aborted
```

Schemas define field types, nullability, primary/unique keys and migration versions. Queries allow only declared fields/operators/indexes, require a tenant-scoped session, cap result size and work, and define cursor tenant binding/expiry. No unbounded full-table scan is a public product operation. Migration, integrity, snapshot and restore are privileged operator workflows behind a separate authorization and filesystem-capability boundary; ordinary application repositories cannot choose arbitrary paths.

## Transactions, cancellation and retries

- Transactions are explicit and short-lived. They hold tenant/workspace scope fixed from begin through commit; scope cannot be changed by an operation argument.
- The implementation declares isolation and conflict semantics. A stale revision, predicate/table epoch change, unique conflict, or catalog change returns a typed conflict; application code may retry only a bounded idempotent operation.
- Every mutating retriable request has a caller-stable idempotency key scoped to principal/tenant and request type. Reuse with a different canonical payload is rejected. Retention and key lifetime need product policy.
- A monotonic request deadline bounds queueing, query execution, lock waits, and commit admission. Cancellation is cooperative before commit. Once durable commit publication begins, cancellation may not retract it; return the committed receipt or an explicit indeterminate outcome and require idempotent status/retry resolution. Never translate a timeout after marker publication into a claim of rollback.
- A successful commit response is returned only after the engine's declared durability point. The receipt includes sequence and durability class; it does not claim machine-power-loss safety unless that guarantee is separately established and tested.
- Abort discards uncommitted application operations. Failure after possible durable commit is `indeterminate/recovery-required`, not ordinary abort. The host stops accepting writes if the owner reports unsafe/recovery-required state.

The P1.1.1 prototype previously stored idempotency keys in one database-wide map rather than scoping them by principal/tenant/request type. P1.2.1 hardens the experimental prototype (`prototypes/cipherdb-p1-1/cipherdb.py`) with `IdempotencyScope` (`organization`, `workspace`, `principal`, `operation_type`, `key`), canonical `intended_ops` digests, bounded FIFO retention with `IdempotencyExpired` tombstones, `TrustedContextIssuer` / `DbAccessContext` / `CipherDBClient` / `ScopedSession`, monotonic `deadline_monotonic`, and `CancellationToken`. Python in-process encapsulation prevents accidental scope selection by repositories/handlers but is not a security boundary against arbitrary code execution. Authentication, FastAPI integration, and macOS/Linux validation remain unimplemented and NOT RUN; see `cipherdb-p1-2-1-boundary-design.md` and `cipherdb-p1-2-1-test-report.md`.

## Error mapping and diagnostics

Stable typed codes include invalid input/schema, conflict, constraint violation, not found or forbidden (mapped to avoid cross-tenant existence leakage), quota/resource limit, deadline exceeded, cancelled, unavailable/recovery required, corrupt store, unsupported contract version, and indeterminate commit. Public errors do not include record values, SQL-like internals, paths, credentials, other tenants' keys, prompts, or document bodies. A correlation ID links to access-controlled structured diagnostics containing safe error code, component, operation class, engine/catalog version, sequence and recovery state.

## Process boundary

The P1.1.2 recommendation is one in-process engine instance in the central platform process. The interface remains deliberately transport-neutral so a future evidence-based move to a separately supervised process need not change domain repositories. If that move is approved, define a version-negotiated request/response envelope, mutual process identity, replay/idempotency, deadline/cancel, bounded frames, safe diagnostics, local-only named pipe or Unix-domain socket, filesystem permissions, health/readiness, restart/reconnect and upgrade compatibility. The engine endpoint must never bind to LAN/public interfaces. Exactly one process owns the database files; all platform workers multiplex through that single owner.

No transport, wire protocol, API version, public API stability guarantee, production context-minting implementation, identity integration, or production authorization behavior is selected or tested by P1.1.2 documentation.
