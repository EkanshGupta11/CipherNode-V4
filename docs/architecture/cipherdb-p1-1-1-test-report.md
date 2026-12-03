# CipherDB P1.1.1 durability and concurrency hardening — test report

**Status:** experimental prototype evidence only. CipherDB is not production-ready and is not integrated into CipherNode.

## Baseline and environment

- Phase 0.6 re-baseline: `79ae8bc`, ancestor of the P1.1 proof.
- P1.1 proof commit: `5f7b5b8`; clean before P1.1.1 edits. The original 11-test suite passed before edits.
- Current machine: Windows 11 build 26300 (`Windows-11-10.0.26300-SP0`), AMD64, AMD Ryzen 7 7445HS with Radeon 740M Graphics, 12 logical CPUs, 16,357,158,912 bytes reported memory (~15.2 GiB).
- Python 3.14.10, Anaconda build, MSC v.1942 64-bit. No third-party dependencies were added.
- Local storage device and filesystem were not identified by available inventory APIs. This matters because fsync and rename behavior depend on filesystem and hardware.
- Work was kept on `main` at the user's direction; no feature branch or PR was created. GitHub CLI credentials were invalid and GitHub API access was blocked, so hosted ARM runner availability could not be verified.
- macOS ARM64 and Linux runs are **NOT RUN**. Machine power loss is **NOT RUN**. See `cipherdb-p1-1-1-macos-arm64-runbook.md`.

## Implemented behavior

The prototype now writes physical format v2. It explicitly rejects the P1.1 format v1 rather than silently reinterpreting it. The WAL remains authoritative and now durably stores catalog snapshots as ordinary checksummed operation/commit transactions. The format version, catalog version, application schema versions, field types/nullability, primary key, unique constraints and migration history are separate catalog data. Schemas load automatically on open.

Schema migration supports additive fields with a validated default or nullable value, and adding unique constraints only when existing records satisfy them. Record rewrites and the catalog version change share one commit. Field removal, type/primary-key changes and removal of existing unique constraints fail closed. Crashes before commit leave the old schema/data; crashes after a durable commit replay the new schema/data.

One process owns a database at a time using OS advisory locking (`msvcrt.locking` on Windows; `fcntl.flock` on POSIX). PID/host text is diagnostic only. The lock is released on close or process death; another opener fails with `DatabaseBusy`. Multiple processes do not share transaction service or write concurrently. Threads use the owner process's serialized commit path.

Transaction validation tracks point reads, absent-key reads, writes/deletes, catalog version and tenant/table epochs for equality queries. The conservative table epoch catches inserts, deletes and updates that can change query results, with false conflicts for unrelated writes to the same tenant/table. Supported operations have optimistic serializable validation within one owner process; there is no MVCC snapshot, arbitrary predicate language, cursor/range API or cross-process concurrency guarantee.

Snapshots are one versioned artifact with schema/catalog metadata, committed sequence, payload length and SHA-256. Publication uses a same-directory temp file, file fsync, atomic no-overwrite hard-link, temp unlink and directory fsync where supported. Restore validates before staging, replays/checks catalog and indexes in a fresh staging directory, then uses a no-replace atomic directory publication primitive (Windows `os.rename`, Linux `renameat2(RENAME_NOREPLACE)`, macOS `renamex_np(RENAME_EXCL)`). Existing-destination behavior is tested on Windows; the race-safety primitive has not been run on Linux/macOS. Windows directory fsync is explicitly reported unsupported by portable Python; this is not a power-loss guarantee.

Write/flush/fsync/publication faults are injectable. A failed operation append/flush stops the handle and requires reopen. Failure while writing or flushing a commit marker returns `CommitIndeterminate`, stops further work and makes no rollback claim. A complete marker replays; an incomplete/uncommitted tail is truncated back to the last committed boundary. Complete checksum/header corruption fails closed. A commit is acknowledged only after commit-marker fsync returns; failures after marker append may still recover as committed.

## Exact commands and outcomes

Final full suite:

```text
python -m unittest discover -s prototypes/cipherdb-p1-1/tests -v
```

Result: **31 tests passed, 0 failed** (latest run 8.3 seconds).

Repeated deterministic suite command:

```powershell
1..3 | ForEach-Object { Write-Output "HARDENING SUITE RUN $_"; python -m unittest discover -s prototypes/cipherdb-p1-1/tests }
```

Result: **31/31 passed in each of 3 runs** (93 test executions total; 25.1 seconds across the runs). The acknowledged-child test itself kills and recovers three child processes per suite run.

Static/syntax and whitespace checks:

```text
python -m py_compile prototypes/cipherdb-p1-1/cipherdb.py prototypes/cipherdb-p1-1/bench.py prototypes/cipherdb-p1-1/tests/test_cipherdb.py
git diff --check
```

Both passed on the final code. No formatter, linter or type checker is configured in the repository or installed in the available command set.

The baseline run before editing was `python -m unittest discover -s prototypes/cipherdb-p1-1/tests -v`: 11/11 passed. During hardening, intermediate runs failed and exposed two real defects: the crash-hook alias was wrong, and Windows text-mode descriptors translated LF bytes inside binary frames, corrupting the WAL after sequence bytes contained `0x0A`. Both were fixed; a dedicated binary-frame test and 500-record reopen benchmark now cover that failure.

## Tested areas and crash observations

The repeated suite covers schema restart/equality and malformed catalog refusal; v1 format rejection; additive and unique-index migration; destructive migration rejection; crash before migration commit and after migration commit; process-local and child-process lock contention; normal close and abnormal process termination followed by reopen; insert/delete/update equality-query phantom conflicts; independent point transactions; idempotency after restart; snapshot no-overwrite, checksums, catalog/index verification, restore publication failure and destination no-replace race; truncated-tail recovery and checksum corruption; fault-injected ENOSPC-equivalent, EIO, EACCES and partial writes; and preservation of a previously acknowledged transaction after injected failures.

The process crash matrix includes journal creation, frame creation, operation append/flush, commit-marker append/flush, catalog creation before/after commit, migration before/after commit, index rebuild, snapshot creation/file fsync/publication, and restore staging/publication. The parent/child acknowledgement test waits for a successful commit receipt, then terminates the waiting child and verifies recovery. That check ran three times per suite run. These are process termination and deterministic fault-injection results, not machine/power-loss proof or real SSD-full/error tests.

At `commit_marker_write`/`commit_marker_flush` failure points, the prior acknowledged row always survived; the new row may be absent or present only when a complete marker remained. In all such cases the failed handle rejected new transactions with `RecoveryRequired`. For snapshot/restore, faults before publication left the requested destination absent. A crash after publication left a complete artifact/destination that restored and passed integrity validation.

## Three-run performance baseline

Command:

```text
python prototypes/cipherdb-p1-1/bench.py 500 3
```

Three fresh temporary databases, each with 500 inserted rows, 500 updates, 500 thread writes (four threads), a full additive migration, index rebuild, snapshot, close/replay and restore. Values below are median with min–max spread:

| Measurement | Median | Min–max |
|---|---:|---:|
| Insert commits/sec | 140.68 | 138.12–151.72 |
| Primary-key reads/sec | 44,055.97 | 41,415.07–45,851.79 |
| Update commits/sec | 90.68 | 87.42–96.00 |
| Four-thread writes/sec | 64.34 | 62.93–67.89 |
| Insert transaction p50 ms | 7.00 | 6.64–7.35 |
| Insert transaction p95 ms | 12.21 | 10.49–12.41 |
| Update commit p50 ms | 10.53 | 9.82–10.77 |
| Update commit p95 ms | 14.42 | 13.39–14.73 |
| Startup/catalog load/WAL replay sec | 0.415 | 0.389–0.452 |
| Migration sec | 0.130 | 0.113–0.131 |
| Index rebuild sec | 0.0265 | 0.0243–0.0271 |
| Snapshot sec | 0.00578 | 0.00552–0.00633 |
| Restore sec | 0.859 | 0.835–0.870 |
| Journal bytes | 599,931 | same in each run |
| Approx journal bytes per record change | 239.97 | same in each run |
| `tracemalloc` current bytes | 2,652,983 | 2,651,882–2,927,114 |
| `tracemalloc` peak bytes | 6,127,609 | 6,126,372–6,401,933 |
| Second-process exclusion probe | rejected in 3/3 | probe latency 263.55–281.99 ms including interpreter startup |

This is a small synthetic Windows microbenchmark. Reads are memory-resident primary-map reads. The byte/record-change value divides WAL bytes by insert, update, concurrent-write and migration record rewrites; it is only a rough ratio, not a full storage write-amplification study. Python allocation tracing excludes interpreter baseline, native buffers, OS cache and process RSS. These figures establish no target, comparison or Mac estimate.

## macOS ARM64 and remaining risks

macOS ARM64: **NOT RUN**. No Apple Silicon machine was available. There is no existing workflow, and `gh auth status` reported an invalid token; the GitHub API request was blocked by the environment network policy. Therefore an account/plan-available GitHub ARM runner could not be verified and no unverified Actions workflow was added. Follow the exact runbook in `cipherdb-p1-1-1-macos-arm64-runbook.md` on a genuine `arm64` Mac before any compatibility claim.

Remaining prototype weaknesses: append-only journal grows without checkpoint/compaction; recovery reads the full WAL into memory; no durable pages or persisted indexes; the secondary index is reconstructed; no cross-process transactions; advisory lock behavior on network/sync filesystems is unsupported; additive-only migrations require rewriting affected records in one bounded transaction; migration payload/frame limit is 4 MiB; hard-link publication support varies by filesystem; Windows directory-entry durability is not established; no encryption/key management; CRC32 protects against accidental frame corruption, not malicious tampering; no OS reboot/power-cut, physical disk-full, actual permission-denied filesystem, Mac/Linux lock/fsync/rename behavior, or workload-scale test has run.

Product choices still open include production format/version migration policy, in-process library versus supervised process, checkpoint/page layout, fsync and machine-loss guarantees, filesystem support matrix, scale/performance envelope, isolation trade-offs, encryption/key custody, backup retention/PITR and the Mac support matrix. Agent Forge/vector storage was not implemented; durable schemas/migrations can represent future AF metadata, and vectors remain a later in-engine DB-02/K-03 extension. Existing AF-01..AF-06 mapping is unchanged.

**Next engineering task:** run the documented full suite and benchmark on a verified Apple Silicon Mac mini/Studio; fix any platform-specific file-lock/fsync/hard-link/rename differences, then repeat the crash matrix there before considering an integrated supervised-process spike.
