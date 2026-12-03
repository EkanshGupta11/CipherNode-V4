# CipherDB P1.1 engineering proof — test report

**Status:** experimental proof executed on a Windows development host; not production reliability evidence. Exact result scope is this commit/worktree and the temporary files created by tests.

## Environment

- OS reported by Python: `Windows-11-10.0.26300-SP0` (Windows 11, build 26300).
- Architecture: AMD64; Python reports 12 logical CPUs. Registry/Node OS APIs report an AMD Ryzen 7 7445HS with Radeon 740M Graphics and 16,357,158,912 bytes total memory (~15.2 GiB). Exact system product model and storage device/filesystem are **NOT AVAILABLE**; WMI inventory access was denied.
- Python: 3.14.10, packaged by Anaconda, MSC v.1942 64-bit.
- Prototype has no third-party runtime dependencies. No Mac hardware was available: Mac ARM64 build, filesystem behavior, packaging, signing and performance are **NOT RUN**. Browser/Device Node/Ollama/platform integration is outside scope and **NOT RUN**.
- Repository baseline: Phase 0.6 re-baseline commit `79ae8bc`; execution was performed on `main` at user direction.

## Prototype actually implemented

`prototypes/cipherdb-p1-1/cipherdb.py` is an isolated experimental Python library. It writes a product-owned append-only `cipherdb.wal` file, with a format header, versioned frame headers, sequence numbers, typed JSON payloads inside CRC32-framed records, operation and commit frames, and `flush`/`os.fsync` before commit acknowledgement. No third-party database or database backend is used. Recovery applies only operations paired with a valid commit marker; a complete uncommitted operation frame is invisible. Partial trailing frame data, invalid header/version, sequence discontinuity, checksum failure and orphan commit fail with `CorruptStore`. The primary map and declared unique-field hash indexes are rebuilt in memory from committed records. There is no persisted catalog or index structure, and other bounded predicates scan.

Typed schemas enforce field names/types, nullability, primary keys, and unique fields. Tenant scope is fixed on a session created through a server-side membership resolver; tests prove scope denial and same-key separation for two org/workspace pairs. Transactions serialize commit via a process-local reentrant lock, validate observed revisions, enforce uniqueness at commit, and support idempotency keys. Snapshots copy the journal under the lock and include length/SHA-256 metadata; restore validates the checksum into a fresh directory. This is a small synchronous library prototype, not a process server and not a product client protocol.

## Commands and test outcomes

Commands executed:

```text
python -m unittest discover -s prototypes/cipherdb-p1-1/tests -v
```

Result: `python -m unittest discover -s prototypes/cipherdb-p1-1/tests -v`: **11 tests passed, 0 failed**. `python -m py_compile prototypes/cipherdb-p1-1/cipherdb.py prototypes/cipherdb-p1-1/bench.py prototypes/cipherdb-p1-1/tests/test_cipherdb.py`: passed. `git diff --check`: passed. The executed tests cover CRUD/reopen, typed validation, primary/unique enforcement, abort, conflicting updates, idempotent retry, concurrent unique-key race, two-tenant same-key isolation and failed membership binding, crash injection at operation append/flush and commit append/flush boundaries, uncommitted operation invisibility, process exit then reopen, truncated/corrupt journal detection, unique secondary index consistency/rebuild, snapshot/restore and snapshot checksum rejection.

Crash boundary observations: after `ops_append` and `ops_flush`, reopen did not expose the record. After `commit_append` but before commit fsync, test permits either absent or present state because the operation was not acknowledged and marker persistence may be indeterminate. At `commit_flush`, process exits before the caller receives a response, but recovery found the record; this is an unacknowledged durable transaction, which is allowed by the stated contract. The ordinary commit path returns only after commit fsync. The tests use process termination (`os._exit`), not machine/power failure. Repeating the suite once is not broad enough to claim a crash-proof engine.

Not implemented/tested: process kill after a client has observed its returned acknowledgement in a distinct parent harness; randomized repeated crash schedules; page/catalog/index corruption (there are no page or durable index/catalog files); schema/catalog serialization round-trip; migration and interrupted migration (no migration engine exists); disk-full and injected OS write errors; multi-process writers/file locking; backup interrupted during publication; encrypted backup; OS crash/power loss; network/process protocol; untrusted-client fuzzing; standard property-based tests. These are **NOT RUN** or unavailable, not passed.

## Performance baseline

Command executed:

```text
python prototypes/cipherdb-p1-1/bench.py 500
```

One run on the environment above produced:

- 500 one-record insert commits: 200.98 ops/s; transaction p50 4.85 ms, p95 7.54 ms.
- 500 in-memory primary-key lookups: 45,351 ops/s (not representative of a disk-backed random-read index).
- 500 update commits: 130.93 ops/s; commit p50 6.98 ms, p95 10.35 ms.
- Four threads, 500 concurrent writes: 98.06 ops/s. This is same-process thread concurrency with serialized journal commits, not multi-process/client protocol throughput.
- Journal size after inserts, updates and concurrent writes: 455,103 bytes; 455.1 bytes per initial insert+update pair (overall journal divided by 1,000; includes concurrent writes and framing, thus rough write-amplification proxy only).
- Python `tracemalloc`: 988,108 current and 1,123,678 peak bytes measured over benchmark allocations; excludes interpreter baseline, OS cache and process RSS.
- Startup/replay: 0.147 s. Integrity/index reconstruction check: 0.049 s. Dataset at that point: 1,000 live records and sequence 3,000.

These are a single microbenchmark run with a small synthetic schema and per-commit fsync on an unidentified Windows storage device. They are not targets, confidence intervals or a comparison to another database. They cannot be generalized to a self-hosted Mac mini/Studio, production tenant mix, realistic payload sizes, or power-loss durability. Rerun with controlled hardware and workload before decisions.

## Weaknesses and decision implications

This proof supports the feasibility of a narrow custom journal, deterministic replay and process-local serializable commit prototype in Python. It does not establish DB-01 completion or production suitability. Major gaps: volatile schema catalog/indexes, no migration system, full in-memory rows on open, O(n) uniqueness checks, no checkpoint/compaction/page files, no cross-process concurrency lock, no authenticated process boundary, session constructor is only a prototype server-side seam, incomplete transaction read-set validation for range queries (phantoms), and no power-loss/OS-specific evidence. `fsync` and atomic rename behavior have not been tested on target Mac filesystems. Snapshot bytes and metadata are separate files; directory fsync and atomic manifest publication are not implemented. CRC32 detects accidental frame damage but is not cryptographic integrity protection.

Vector storage/retrieval remains unimplemented. The design proposal is transactional vector values plus staged index versions in P3/K-03, built within this same owned engine and guarded by tenant filters. Agent Forge is only a preliminary schema/lifecycle proposal; it needs tenant-owned immutable versions, activation references, source/provenance/license/effective-date records, and later vector retrieval references. AF-01..AF-06 are proposed and mapped to P3 design, with actual Forge implementation later and approval-dependent.

Mac-specific compatibility is **NOT RUN**. Production language/process choice, page or segment format, catalog durability, serializability scope, lock model, group commit, file encryption/key custody, migration/rollback guarantees, backup/PITR policy, scale envelope, and supported Mac hardware/storage remain open owner decisions. The next engineering task should be a P1.1.1 design repair: add durable versioned catalog/migrations and cross-process exclusion, then repeat the crash/corruption/backup matrix on an ARM64 Mac before selecting a production engine boundary.
