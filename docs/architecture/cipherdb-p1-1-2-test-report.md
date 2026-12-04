# P1.1.2 headless host and CipherDB owner boundary — evidence report

**Status:** architecture/documentation step plus one experimental prototype test. No CipherNode platform host, web API, identity system, production database client, PWA, service installer, launchd/systemd unit, or database process boundary was implemented. P1.1.1 remains an isolated disposable proof.

## Baseline and environment

- Baseline verified: `c8eed5a4dafd27d1fd15a07b28fff66d9afda2fc` on `main`, clean before edits. This includes Phase 0.6 re-baseline `79ae8bc` and P1.1.1 hardening.
- Current environment: Windows 11 build 26300, AMD64, AMD Ryzen 7 7445HS with Radeon 740M, 12 logical processors, ~15.2 GiB reported memory.
- Python 3.14.10, 64-bit Anaconda build, MSC v.1942 (`Windows-11-10.0.26300-SP0`, AMD64).
- Storage device/filesystem model was not reported by the available inventory APIs.
- Work remained on `main` at the user's direction. No feature branch, push, or PR was created. Git working-tree/commit state is recorded by the task completion, not part of engine evidence.

## Architecture decision

Recommend one in-process CipherDB instance owned by one central platform process for P1.2, pending explicit product-owner approval. It follows the modular-monolith design, avoids introducing IPC/service lifecycle complexity without evidence, and preserves exactly-one-process ownership. Multiple requests/users can share the owner; journal commits remain serialized and conflict handling remains the engine contract. A separate process is a conditional later option if measured fault isolation, service identity separation, independent upgrades, or multiple application workers justify the costs. It does not itself remove the prototype's single-writer serialization.

No production host or authentication was implemented. The typed server-only database context, headless lifecycle, compatibility dimensions, private database boundary, HTTPS requirements, launchd/systemd requirements and unresolved decisions are proposals in `p1-1-2-central-host-and-db-owner.md` and `cipherdb-client-boundary.md`.

## Actual validation commands and outcomes

```text
python -m unittest discover -s prototypes/cipherdb-p1-1/tests -v
python -m py_compile prototypes/cipherdb-p1-1/cipherdb.py prototypes/cipherdb-p1-1/bench.py prototypes/cipherdb-p1-1/tests/test_cipherdb.py
python prototypes/cipherdb-p1-1/bench.py 500 3
```

The expanded suite includes a concurrent tenant-session test. It uses the prototype's existing test-only membership callback; it is not a production authentication test. The first exploratory run failed because that callback admitted only `alice`; the test fixture was corrected to admit its second test principal, and the final required run below passed. The Windows workflow source was added but has not run on GitHub Actions from this change.

The added concurrent-session case also passed in three focused repeats using `python -m unittest test_cipherdb.CipherDBTests.test_multiple_tenant_sessions_share_one_owner_under_concurrent_requests` from `prototypes/cipherdb-p1-1/tests` (1/1 each; 0.210 s, 0.250 s and 0.222 s).

| Check | Result |
|---|---|
| Full unittest suite | **32 passed, 0 failed**, final run 7.966 sec |
| `py_compile` | **passed**, command above |
| Three-run benchmark | **passed**, command above; median and min–max shown below |
| Windows GitHub Actions workflow | NOT RUN (requires push/PR runner) |
| macOS ARM64 host | NOT RUN |
| Linux host | NOT RUN |
| Browser compatibility | NOT RUN |
| Headless launchd/systemd operation | NOT RUN; no service implementation |

Windows benchmark summary (500 records per sample, three temporary databases; median and min–max):

| Measure | Median | Min–max |
|---|---:|---:|
| Inserts/sec | 141.34 | 132.87–141.45 |
| Primary reads/sec | 41,167.51 | 40,054.15–47,016.34 |
| Updates/sec | 88.41 | 82.90–93.03 |
| Four-thread writes/sec | 63.13 | 62.78–67.26 |
| Insert commit p50 ms | 7.09 | 6.88–8.12 |
| Insert commit p95 ms | 11.58 | 11.53–11.95 |
| Update commit p50 ms | 10.96 | 10.44–11.55 |
| Update commit p95 ms | 14.14 | 12.88–15.04 |
| Startup/catalog load/WAL replay sec | 0.405 | 0.397–0.408 |
| Migration sec | 0.113 | 0.111–0.123 |
| Index rebuild sec | 0.0267 | 0.0244–0.0310 |
| Snapshot sec | 0.00715 | 0.00682–0.00727 |
| Restore sec | 0.852 | 0.840–0.865 |
| Journal bytes | 599,931 | same in all runs |
| Approx WAL bytes per record change | 239.97 | same in all runs |
| `tracemalloc` current bytes | 2,652,874 | 2,651,838–2,927,141 |
| `tracemalloc` peak bytes | 6,127,500 | 6,126,336–6,401,935 |
| Second owner process rejected | 3/3 | 296.21–321.14 ms probe including process startup |

These numbers are a small synthetic Windows prototype baseline only; primary reads are memory-resident map reads, and the WAL/record-change ratio is not full-device write amplification. They are not Mac mini/Mac Studio estimates. No performance target is set.

## Tested, simulated and untested behavior

**Actually tested on Windows:** the existing durability/concurrency suite plus the added multi-tenant-session concurrency proof, executed with the commands above. It uses real temporary journal files and real threads/processes where existing tests specify. The new case demonstrates one owner serving concurrent prototype sessions with two org scopes and overlapping row identifiers; it does not establish platform API behavior, authorization, capacity, fairness, or production readiness.

**Simulated only:** the existing P1.1.1 fault injection is deterministic Python-level injection, not physical storage failure. Earlier process-crash tests remain subprocess evidence. Neither is a machine power-loss test.

**Not tested:** hosted or self-hosted platform operation; real user/session/membership authentication; browser-to-host TLS/auth; Windows/macOS/Linux browser matrix; optional Device Node; headless service startup; launchd, systemd; multiple platform worker routing; macOS ARM64 or Linux file locks/fsync/rename behavior; filesystem failure/power-loss; GitHub Actions workflow execution. The repository currently contains no client-facing application or server API code, so an automated scan/test proving that such code cannot access CipherDB directly is not yet applicable; the new boundary specifications explicitly prohibit it.

## Remaining risks and decisions

- The P1.1.1 code is experimental; its in-process lock, transaction semantics and synchronous fsync path do not establish production throughput or availability.
- The prototype's idempotency map is database-global, not scoped by tenant/principal/request type; cross-tenant key reuse is not tested and needs a scoped production contract/test before P1.2 relies on it.
- Shared process fate between web API and database engine is accepted by the recommendation; prove recovery and availability under product lifecycle before approval.
- Decide whether one API process suffices for the first workload; if not, choose a single-owner IPC service before enabling independent web workers.
- Define context minting/revalidation only when real identity and membership services exist. The prototype callback must not be treated as authentication.
- Approve browser matrix, HTTPS/reverse-proxy model, secret custody, service account and file permissions, launchd/systemd restart/shutdown/update behavior, backup policy, workload envelope, durability contract and Mac/Linux support levels.
- No production reliability, server OS, browser compatibility, security certification, air-gap readiness, or Mac/Linux compatibility claim follows from this work.

**Next engineering task:** implement P1.2's real central identity/membership and server-minted scoped CipherDB repository context behind the versioned platform API, with an actual multi-tenant integration test on the single owner; then test the host lifecycle on a native Apple Silicon Mac before deployment support claims.
