# CipherDB architecture specification

**Status:** proposed subsystem contract only. CipherDB does not exist yet. No format, protocol, language, versions, implementation or compatibility is approved. This specification constrains the proof and v1 scope; the engine design remains subject to product-owner approval and engineering spikes.

## Purpose and boundary

CipherDB is CipherNode's product-owned database engine integrated into hosted and self-hosted deployments. It is not a wrapper around a third-party database, a JSON-file store, or an attempt to clone PostgreSQL. The central platform and node-facing services use a typed client API. Domain modules never depend on storage-file layouts or engine internals. No fallback database is allowed.

Initial deployment topology keeps CipherDB integrated with the headless central host. P1.1.2 recommends one in-process library instance owned by the one central platform process for P1.2, subject to product-owner approval and later workload/OS evidence. This preserves the modular-monolith deployment and avoids adding IPC/lifecycle complexity without showing a throughput or isolation need; it does not change the one-process-one-directory owner invariant. A separately supervised local process remains a future option if measured failure-isolation, distinct service-identity, independent-upgrade, or multi-worker needs justify the cost. If selected, all platform workers use its private authenticated, bounded, versioned local interface; it never listens on a LAN or public interface. The deployment still includes the product-owned engine and is not a separate customer-managed database prerequisite. Device Nodes do not contain copies of the central database; any future local cache remains a separate limited subsystem.

## V1 scope: limited durable typed database API

1. **Persistent storage:** versioned binary page/segment files with explicit format version, checksums, catalog metadata and atomic durable commit. Never persist untyped arbitrary object blobs as the schema system. Canonical serialization and byte-order/format evolution must be specified before implementation.
2. **Typed catalog:** named databases/namespaces, tables/collections, fields, scalar types, nullability, keys, unique constraints and declared indexes. Schema changes are versioned migrations with preflight, transactional application where possible, migration journal, backup/recovery plan and no silent destructive migration.
3. **Client protocol:** trusted server-only typed client interface with versioned contract, typed request/response/error envelopes, bounded operations, request IDs, deadlines and cancellation. Browser/Device Node traffic goes through the central platform API; it never exposes a raw database port or DB credentials. The P1.1.2 internal boundary proposal is documented in `cipherdb-client-boundary.md`. Any future process transport remains a separate version-negotiated local IPC decision, not an LAN-facing listener.
4. **Operations:** typed CRUD, bounded predicate/filter operations, ordered scans and explicit index lookups. Avoid general SQL in v1 unless a separate decision approves its complexity. No arbitrary procedures or user-supplied query execution.
5. **Transactions/concurrency:** atomic transaction boundary for reads/writes, defined isolation semantics, conflict detection, lock/lease strategy and bounded wait/deadlock behavior. Recommended initial target is serializable logical transactions with optimistic conflict detection or a clearly specified strict-serial execution model; select by concurrency spike, not assertion. Idempotency keys are needed for retried platform operations.
6. **Crash-safe journal:** WAL or an equivalent append-only commit journal with record framing, sequence numbers, checksums, commit markers and defined fsync/durability configuration. Recovery replays only complete validated commits; partial/corrupt tails are quarantined/repaired deterministically. Durability semantics must be observable to callers.
7. **Recovery/diagnostics:** startup recovery, integrity checker, offline repair/restore tool, health state, catalog/version report, log/journal diagnostics and actionable corruption errors. Recovery must never silently discard acknowledged committed transactions.
8. **Indexes:** primary/unique indexes plus a small selected ordered secondary index type for v1. Index rebuild from canonical records; consistency checks and crash-safe index updates. Exact data structure is a spike decision.
9. **Tenant-aware enforcement:** tenant/workspace ownership columns/keys are mandatory for tenant-owned records; access context derives from verified server principal/membership. Engine/API must prevent operations without tenant scope and enforce tenant key prefixes/constraints below the UI layer. Security review decides whether row-level checks belong in engine, trusted data-access layer, or both; minimum is defense in depth with adversarial tests.
10. **Backup/restore:** consistent snapshot plus journal boundary and manifests, checksums, format/version metadata; restore into isolated target; point-in-time recovery only if journal retention and product requirements approve. Backup encryption/key management is separate policy and must be designed before claims.
11. **Vector extension in same engine roadmap:** K-03 adds vector scalar/column representation, dimension/type validation and exact similarity scan first; approximate index is a later measured optimization. Vector index is maintained/rebuilt and recovered under the same transaction and tenant visibility rules. Do not introduce pgvector or external vector DB.

## Explicit v1 non-goals unless approved

SQL grammar/compatibility, PostgreSQL wire compatibility, stored procedures, user-defined extensions, distributed transactions, replication, clustering, sharding, active-active multi-region, arbitrary online schema transformations, external database adapters, general-purpose analytics/warehouse semantics, and automatic offline multi-writer merge. These are not hidden requirements and may not be advertised as capabilities. Scale/availability targets must be decided before broad implementation.

## Proposed API boundary (illustrative, not frozen)

```text
DatabaseClient.open(tenant_context, protocol_version)
  -> Session
Session.begin(read_only?, idempotency_key?) -> Transaction
Transaction.get(schema, key) -> Optional<TypedRecord>
Transaction.insert(schema, typed_record) -> Key
Transaction.update(schema, key, expected_revision, patch) -> Revision
Transaction.delete(schema, key, expected_revision) -> DeleteResult
Transaction.query(schema, typed_filter, order, limit, cursor?) -> Page<TypedRecord>
Transaction.commit() -> CommitReceipt(sequence, durability)
Transaction.abort()
Session.migrate(migration_id, typed_migration) -> MigrationReceipt
Session.check_integrity(scope) -> DiagnosticReport
Session.snapshot(destination_capability) -> SnapshotManifest
Session.restore(source_capability, policy) -> RestoreReport
```

All methods require authenticated principal and tenant/workspace scope. Browser and Device Node clients call platform APIs; they never connect directly to CipherDB. API errors are typed (`invalid_schema`, `conflict`, `not_found_or_forbidden`, `quota`, `corrupt_store`, `unavailable`, `unsupported_protocol`, `deadline_exceeded`) and must not reveal another tenant's existence. A query API must enforce bounds and allowlisted operators. Illustrative names are not approved public APIs.

## Storage, transactions and recovery design options

| Concern | Viable options | Proposed investigation/default, pending evidence |
|---|---|---|
| Engine boundary | In-process library; supervised local server process | P1.1.2 recommends one in-process owner in the central platform process for P1.2: the proof has one serialized writer and there is no workload/fault evidence that IPC is justified. Reconsider a supervised local process only if measured failure isolation, OS identity separation, upgrades or multi-worker deployment justify its added protocol/lifecycle. One process owns files in either design; never expose the engine on LAN. |
| Record layout | Append-only segments; fixed/variable page store; hybrid pages + journal | Hybrid page/segment store with append-only WAL is a candidate, not decision. Measure write amplification, compaction, crash recovery and portability. |
| Concurrency | Single-writer queue; MVCC; locks plus optimistic revisions | First prove serializable transactions under concurrent clients. Choose the simplest semantics meeting multi-tenant platform throughput; document isolation precisely. |
| Durability | fsync each commit; grouped commit; configurable durability | Acknowledge commit only after declared durability point. Group commit only with truthful durability response and crash tests. |
| Indexes | B-tree-like ordered index; hash index; log scan | Primary/unique plus one ordered index; canonical records allow full rebuild. Measure write atomicity and recovery. |
| Migration | Exclusive maintenance window; transactional catalog migration; shadow-copy migration | Versioned migration journal and backup-gated destructive changes; define crash behavior at every migration step. |
| Vector | Exact scan; HNSW-like approximate index; other ANN | Exact vector scan initially for correctness; approximate index only after representative dataset and recovery/tenant tests. |

## Threat model

Assets: tenant records, identity/device membership, secrets/references, vector embeddings, audit logs, journal/snapshots and schema. Threats: tenant-context spoofing, confused deputy via platform service, unauthorized raw DB client, malformed protocol, replay, concurrent TOCTOU writes, crash/truncated journal, bit rot/corruption, malicious migration, path traversal in backup/restore, resource exhaustion, side-channel tenant existence, stolen backups and compromised host administrator.

Controls required: no browser/device raw DB credentials; mutually authenticated or process-authenticated internal client; server derives tenant scope from verified claims; least-privilege service identities; field/type/size validation; bounded operations; revision/conflict control; checksums and commit sequence; secure file permissions; backup encryption/key policy; no prompt contents in engine diagnostics; tenant isolation tests at API and storage boundary. A host administrator can usually inspect local server state; encryption and threat assumptions must state this limit.

## Required tests and acceptance evidence (all NOT RUN)

- Contract/property tests for schema typing, serialization round-trip, protocol versioning, bounds, error mapping and migration compatibility.
- Concurrent clients: overlapping reads/writes, unique-key races, conflicting updates, serializability, deadlock/timeouts, retries/idempotency, tenant-scoped high concurrency.
- Crash matrix: terminate at every journal append/flush/commit marker, page/index write, checkpoint, compaction and migration boundary; reopen and prove every acknowledged transaction durable and every unacknowledged transaction either absent or explicitly indeterminate per contract.
- Recovery: clean shutdown/start, abrupt process kill, OS restart simulation, interrupted restore, journal replay, snapshot+journal restore and repeatability.
- Corruption: mutate/truncate journal, catalog, pages, index and snapshot; detect, isolate affected scope, never silently serve bad data; prove index rebuild and documented repair path.
- Isolation: two organizations, same keys/IDs, adversarial tenant-context substitution, guessed cursors, export/backup access, vector filters; no cross-tenant reads, writes, counts or distinguishable forbidden existence.
- Migration: upgrade fixtures across schema versions, crash during migration, rollback/restore, incompatible version refusal.
- Performance/resource gates set only after tenant, dataset and hardware targets approved; report throughput, p50/p95, recovery duration, disk amplification and memory.
- Backup restore into clean isolated instance and cross-reference integrity.

## Open CipherDB decisions

Engine language/runtime and production approval of the P1.1.2 in-process recommendation; whether P1.2 runs one platform worker or needs a single-owner IPC service; on-disk format; page/segment layout; WAL record/durability model; transaction isolation and concurrency; query operator set; index family; tenant enforcement layer; encryption/key strategy; migration semantics; backup/PITR expectations; vector dimensions/metric/index; scale and availability envelope. Resolve through PD register and P1.1/P1.2 evidence; no implementation or performance claim is implied.
