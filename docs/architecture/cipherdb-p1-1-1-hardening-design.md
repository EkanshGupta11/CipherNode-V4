# CipherDB P1.1.1 durability and concurrency hardening design

**Status:** engineering proposal implemented only as an experimental proof. Nothing here approves a production format, runtime, deployment boundary, or compatibility policy.

## Starting evidence and scope

The prior P1.1 proof is commit `5f7b5b8`; Phase 0.6 is its ancestor (`79ae8bc`). Its 11 tests pass on the current Windows environment. Inspection confirmed volatile schemas, process-only locking, point-read validation without query-range validation, and two-file snapshot publication. P1.1.1 remains isolated under `prototypes/cipherdb-p1-1/`; I-01/DB-01 are the affected requirements, and DB-02/AF-01..AF-06 remain future storage constraints. No application modules or requirement IDs change.

## Format and durable catalog

Use physical format version 2, with the version identified in a new database header and every WAL frame. Format 1 is rejected with an explicit unsupported-format/migration message; this proof does not reinterpret or auto-upgrade P1.1 bytes. Catalog version is separate from physical format. Each table schema has its own application schema version. The catalog contains typed fields, nullability, primary key, unique fields, schema version, and migration IDs/history.

Catalog changes are journal transactions: a catalog/schema mutation is part of an operation frame and becomes visible only with that transaction's validated commit marker and fsync. Startup replays committed catalog mutations and refuses malformed, incompatible, or inconsistent metadata. Schema creation is explicit. Migrations are exclusive, deterministic typed operations. The supported first migration is additive fields with validated defaults or nullable values; primary key changes, type changes, field removal, or any destructive change are rejected. Record rewrites and the new schema/catalog version commit in the same WAL transaction. Interrupted pre-commit migration remains invisible; a valid committed migration replays fully. No separate materialized catalog file is authoritative.

This keeps one recovery authority and avoids a second atomic-publication protocol. The trade-off is WAL growth and catalog reconstruction cost. Checkpointing/compaction and online migrations remain future work.

## Single writable owner

One `CipherDB` instance/process owns a database directory at a time. Acquire an OS-managed exclusive lock on a stable lock file before opening/creating the journal: `msvcrt.locking` on Windows and `fcntl.flock` on POSIX (macOS/Linux). The operating system releases the lock after process termination; PID metadata is diagnostic only and never determines lock ownership. A second opener fails fast with a typed `DatabaseBusy` error. `close()` releases the descriptor/OS lock; context-manager close is supported. This intentionally provides no multi-process transaction service; multiple threads share one owner and its process lock.

OS file-lock semantics vary across local, network and synchronized filesystems. Only local filesystems on the tested OS are in scope; this is not a cross-host lock.

## Transaction isolation and phantoms

Contract: optimistic serializable validation within one owner process for supported point reads, writes/deletes, and bounded equality queries. Point reads record a key revision, including absence. Equality queries record a conservative tenant/table epoch. Every committed write advances epochs for affected tenant/table scopes. Commit validates point revisions and all observed epochs under the writer lock before append. This prevents inserts, deletes, and updates that could change a query result from passing unnoticed. It can reject transactions whose query result would not actually change; this false-conflict cost is accepted for the proof. Unique constraints are rechecked against the latest committed state at commit. Read-your-writes applies to points and equality queries. Abort writes no commit record.

This is not MVCC: reads are current reads, not a stable historical snapshot, and commit validation rejects intervening changes. The supported operation set is deliberately narrow. No arbitrary predicate, range scan, pagination/cursor, or cross-table serializable guarantee is claimed. Idempotency keys remain digest-bound and durable.

## WAL durability and failure states

WAL frames have magic, format version, kind, sequence, bounded payload and CRC32. An operation frame is completely appended and fsynced before its commit marker is appended. A commit is acknowledged only after a complete marker is written and its fsync returns successfully. An exception during operation append/flush leaves no acknowledged commit and moves the live handle to recovery-required; writes stop until reopen. A failure after commit-marker append begins or during marker flush raises `CommitIndeterminate`, marks the handle recovery-required, and makes no rollback claim; reopening deterministically decides from a complete valid marker. A returned successful commit receipt is the acknowledgement point. This does not prove survival of hardware/controller caches or machine power loss.

Storage operations expose deterministic injection points for pre-write, partial write, flush/fsync, and publication failures. Fault-injection results are distinct from actual hardware failures. Unexpected filesystem errors are wrapped with operation/path context while preserving the original cause.

## Snapshot and restore

Snapshot artifact is one self-describing file containing a versioned envelope, canonical manifest and exact journal bytes. The manifest records physical format, catalog version, committed sequence, canonical schema metadata, payload size and SHA-256. Under the owner lock, the WAL is fsynced and copied to a unique temporary file in the destination directory; the temp file is fsynced, then hard-linked to the final name for atomic no-overwrite publication, then the temporary link is removed. The containing directory is fsynced where supported. Existing destinations fail closed.

Restore validates the entire envelope and digest before writing into a unique staging directory. The staged journal is flushed, reopened, fully replayed, and checked against its manifest/catalog/indexes. Only then is the staging directory atomically renamed with no-replace semantics: Windows `os.rename`, Linux `renameat2(RENAME_NOREPLACE)`, or macOS `renamex_np(RENAME_EXCL)`. Unsupported OS/filesystem primitives fail closed; Linux filesystem support for the flag is required. Crash leftovers are staging artifacts, not valid destinations; they are never silently adopted. Restore never overwrites an existing database. The no-replace publication primitive is exercised on Windows only in this environment; Linux/macOS behavior awaits target runs.

POSIX directory fsync is attempted and tested only on the actual POSIX host if available. Windows directory handles do not use the same portable Python fsync path; file fsync and atomic same-volume operations can be tested there, but power-loss and directory-entry durability are not claimed. Hard-link support is filesystem-dependent; unsupported publication fails safely rather than falling back to overwrite-prone replacement.

## Crash/recovery matrix

Inject after journal creation, partial operation write, full operation append, operation fsync, partial/complete commit marker append, commit fsync, acknowledged response, catalog transaction, migration record/commit, index rebuild, snapshot temp write/fsync/publication, restore staging write/rename, and close/reopen. A parent/child acknowledgement harness kills the child only after its successful receipt is sent to the parent. All acknowledged commits must replay. Pre-marker failures are absent; marker-append/fsync failures are explicitly indeterminate and require reopen. Acknowledged transactions are not discarded by recovery. These are process-crash tests, not machine-failure tests.

## Agent Forge and vector extension

No Forge or vector behavior is added. The versioned catalog can describe future tenant/workspace tables for immutable Forge versions, source/provenance/license/effective-date/legal metadata, document references, retrieval/index versions and user/session activation references. Later DB-02/K-03 vector records and index-version activation must use ordinary WAL transactions and tenant scope. Existing AF-01..AF-06 stay mapped to P3 design and approval-dependent later implementation.

## Remaining decisions

Production owner decisions remain open for: format compatibility/migration from prototypes, approval of the P1.1.2 in-process owner recommendation and one-platform-worker assumption, whether later workload evidence warrants a supervised IPC service, fsync policy and machine-loss guarantee, catalog/checkpoint format, isolation/performance trade-off, supported filesystems, backup encryption/retention, and exact Mac ARM64 release matrix. This prototype does not establish those decisions.
