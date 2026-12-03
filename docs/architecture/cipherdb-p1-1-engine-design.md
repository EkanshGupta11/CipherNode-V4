# CipherDB P1.1 engineering proof — design

**Status:** proposal and experimental proof plan; not an approved production architecture. P1.1 is scoped to a disposable isolated prototype. Product constraints: self-hosted Mac mini/Mac Studio first; browser clients use the platform API, never the database protocol; no external database backend or fallback.

## Questions and candidate comparison

The proof compares implementation shapes rather than pretending a short spike can settle production selection. Candidates for an engine language are Python (existing platform direction, fast iteration, portable standard library, but manual byte-format and locking discipline and GIL/process limits), Rust (memory safety and strong systems control, but a separate runtime/toolchain and higher implementation/maintenance cost), and Go (portable compiled process and straightforward concurrency, but a second product language and less direct alignment with the planned Python platform). This environment exposes Python 3.14.10, Rust/Cargo commands, and Node; the Rust tool reports a path canonicalization warning in this environment, so no Rust compatibility evidence is assumed. Python is selected for the proof to minimize unverified toolchain/dependency variables and exercise the proposed platform runtime; this is not a final language decision.

| Concern | Candidate trade-offs | Proof choice and reason | Open decision |
|---|---|---|---|
| Library vs supervised process | Library avoids IPC/packaging; failure shares API process. Process contains crashes/upgrades but adds local auth, lifecycle, protocol and packaging. | In-process library only, to test storage semantics first. Narrow API object; no network listener. | Compare both under the real platform workload before P1 integration. |
| Storage | Fixed pages give bounded reads but require allocator/page/WAL complexity; immutable segments simplify recovery but need compaction; append log has high write amplification. | Single append-only framed journal is canonical data; indexes are rebuildable memory structures. No page allocator or compaction in proof. | Page/segment/checkpoint format and compaction require measurements. |
| WAL/durability | fsync each commit is simple and costly; group commit amortizes flush but complicates truthful acknowledgement. | Frame header + canonical payload + CRC; commit record; fsync after commit record before acknowledgement. One process lock serializes append. | Directory/file creation durability, platform flush semantics, group commit policy. |
| Isolation | Global serialization is easy to reason about; row locks can deadlock; MVCC adds versions/visibility and vacuum. | Optimistic snapshot revision check plus serialized commit validation; serializable transaction execution through read/write set validation. | Workload evidence before MVCC or parallel commit. |
| Indexes | B-tree supports ordered queries but requires durable structural updates; hash index is not ordered; scan is simple. | Prototype uses a primary-key map and in-memory unique-field hash indexes rebuilt from committed canonical records. Other bounded predicates scan. | Durable ordered B-tree/page design after scale and query workload decisions. |
| Protocol | HTTP/TCP expands exposure; local IPC has platform differences; in-process typed calls are smallest. | Typed Python API with explicit tenant context and operation IDs; no browser/device exposure. | Internal RPC/version negotiation for process boundary. |
| Tenancy | Caller fields are spoofable; engine-only tenant IDs do not establish identity. | Session is created from an authenticated server principal/membership resolver; client payload has no authority to select scope. Engine keys include organization and workspace. | Platform identity integration and defense-in-depth boundary. |
| Migration | In-place changes simplify small stores but complicate interruption; shadow copy costs space. | Versioned catalog and exclusive migration transaction; refuse unsupported format. Prototype migration fault tests. | Production compatibility and rollback policy. |
| Backup | Copying a live append file risks torn snapshots; checkpoint/snapshot needs a consistent sequence boundary. | Lock, copy canonical journal to a temp destination, checksum and atomically publish; restore validates into a new directory and rebuilds indexes. | Encryption/key custody, retention, PITR. |
| Mac packaging | Python runtime bundle is straightforward but must be shipped; Rust/Go binaries are self-contained but platform builds/signing remain. | No Mac hardware available; no compatibility claim. | ARM64 Mac build, filesystem behavior, signing/notarization and resource measurements. |

## Experimental storage and transaction design

The prototype lives outside application packages and is explicitly disposable. One database directory contains a format header/catalog and append-only journal. Frames carry magic, format version, monotonically increasing sequence, kind, payload length, payload and CRC32. A transaction consists of operation frames and a commit marker containing transaction ID and operation count; the caller receives `committed` only after the complete marker is flushed. Recovery accepts only contiguous, checksum-valid committed transactions. An incomplete final transaction is reported as interrupted/unacknowledged and ignored; malformed middle frames, sequence gaps and checksum failures fail open with an actionable corruption error. It never repairs by silently truncating corruption.

Canonical typed values use a stable, bounded encoding; schemas declare scalar field types, nullability, primary key and unique secondary fields. Decoding validates both schema and payload. Primary and unique indexes are derived only from committed canonical records and can be checked/rebuilt. Updating/deleting records requires the revision observed by the transaction. Commit serializes access to the journal and validates the snapshot/read set and uniqueness against the latest committed state; conflicts abort. This is a small serializable optimistic model, not MVCC. Idempotency keys map to durable commit receipts and must have a stable operation digest; reuse with a different digest is rejected.

Each transaction is atomic at replay: no operation becomes visible unless its commit marker validates. Abort writes no commit marker. Crash injection points bracket frame append, flush and marker append/flush; tests kill a subprocess and reopen. Durability claim is limited to acknowledged commits on this Windows development machine and filesystem under tested process crashes; power-loss guarantees are not inferred.

## API, tenant and security boundary

Prototype calls are typed library methods (`open`, `begin`, `insert`, `get`, `update`, `delete`, `query`, `commit`, `abort`, `check`, `snapshot`, `restore`). No SQL, raw path operations, arbitrary predicates or network port. Queries are bounded and use declared fields/operators. A server-owned session factory receives a verified principal and membership lookup; tenant/workspace scope is fixed on the resulting session. No operation accepts a replacement tenant from its request payload. Two tenants may use identical application keys because the physical index key is `(organization, workspace, table, key)`.

This does not prove platform authentication, OS account isolation, encryption at rest, malicious in-process caller resistance, or remote protocol security. Journals and snapshots may contain customer data and require service-account file permissions and a separately approved encryption/key policy before product use.

## Schema evolution, backup and vector extension

Catalog format version is distinct from application schema version. A migration has a stable ID, source/target schema versions and replayable typed transformation; migration begins only after validation and maintains a recoverable migration marker. Unsupported versions fail closed. The proof is expected to expose migration interruption limitations rather than claim arbitrary online migrations.

Snapshots bind database/catalog format, committed sequence, schema versions, byte length and SHA-256. Restore validates metadata/checksum and replays into an isolated new database directory, then checks record/index consistency. Publication/retention and backup encryption remain unresolved.

Future vector support (DB-02/K-03/P3) should add a typed vector value with fixed dimension/metric metadata and a transactional index-version catalog entry. Canonical vectors and index delta/rebuild metadata must participate in the same commit sequence and tenant visibility checks. Start with exact scans; add approximate indexes only after measured need. A rebuild must be staged and atomically activate a new index version. P1.1 implements no vector storage or retrieval.

## Agent Forge storage implications

Future AF records need tenant/workspace-owned Forge identities, immutable version records, activation references scoped to a user/session, source/provenance records, document references and metadata (publisher, URL, retrieval/effective dates, version, jurisdiction, authority, license), ingestion/index version and explicit gaps/conflicts/supersession. Large source bodies should use a separately designed authorized artifact/document store with CipherDB references, not unbounded catalog blobs. Provenance and permissions must follow every retrieval. Refresh adds a version and cannot overwrite the previous one. No Forge behavior is implemented in this proof.

## Requirement and evidence mapping

P1.1 concerns I-01, DB-01 and the CipherDB contract portion of DB-02. P1.1 tests are a subset of `docs/testing/acceptance-criteria.md`; any unrun crash point, filesystem, migration edge or platform is explicitly NOT RUN. Agent Forge requirements AF-01 onward are proposals mapped to P3 (knowledge/RAG foundation) with implementation dependent on approved scope and P3 retrieval/index work. Existing IDs stay unchanged.

Decision owners still need to approve engine language/boundary, format and durability semantics, target dataset/throughput, isolation/query/index scope, file encryption/key handling, migration compatibility, backup/PITR policy, Mac release matrix, and Forge source/authority/retention policies. No owner decision is inferred here.
