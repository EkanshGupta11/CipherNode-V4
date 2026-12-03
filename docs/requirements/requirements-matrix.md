# CipherNode V4 requirements traceability

Phase 0.6 re-baseline. All items are planned, not implemented. Existing requirement IDs are preserved verbatim. New IDs explicitly capture product-owner corrections that were previously missing. Acceptance statements are prospective; test status is NOT RUN.

## Workspace

| ID | Requirement | Dependencies | Acceptance evidence |
|---|---|---|---|
| W-01 | Conversational web interface; persistent conversations and threads | Web app, platform API, CipherDB, tenant identity | Browser CRUD/reopen/restart persistence; verify owner/workspace scope and tenant isolation against real CipherDB. |
| W-02 | Streaming responses | Web event protocol, inference routing, Device Node | Real browser stream; cancel/disconnect/reconnect behavior and durable final state verified. |
| W-03 | Local model discovery/management/switching; Ollama | Paired Device Node, outbound node channel, capability discovery | Discover installed runtime models on paired node; use discovered IDs; runtime/model unavailable states tested. |
| W-04 | Multimodal inference, vision/image understanding | Capability negotiation, local file grant, supported model | Real selected model on target node; reject unsupported capability; scoped file access proven. |
| W-05 | Voice interaction | Device permissions, audio engines | Record/import, transcribe, synthesize, playback using real selected engines; offline status tested. |
| W-06 | Image editing | Local/selected image engine, artifacts | Real derived image, provenance and scoped storage; unavailable engine is explicit. |
| W-07 | Offline-first operation | Device-local assets, central offline policy/sync model | Declared offline workflows pass network-disabled tests; synchronization/conflict limits explicit. |

## Organizations and Device Node (new IDs from authoritative correction)

| ID | Requirement | Dependencies | Acceptance evidence |
|---|---|---|---|
| ORG-01 | Multi-tenant organizations, users, workspaces, memberships, Admin/Researcher/Analyst roles, invitations, device registration and revocation; strict tenant/resource isolation from the beginning | CipherDB tenant-aware authorization, identity, central API, audit | Two-tenant adversarial suite across every resource/API/job/artifact; role matrix; invitation lifecycle; device registration/revocation; no cross-tenant reads/writes, streams, retrieval or artifacts. |
| NODE-01 | Cross-platform native Device Node with device identity, authenticated outbound connection, pairing/revocation, scoped capability grants for local models/files/hardware and later desktop/execution capabilities; no arbitrary inbound remote-control port | Central identity/control plane, secure channel, capability broker, OS adapters | Windows/macOS/Linux target tests before each support claim; pair/approve/revoke; outbound-only reachability; expired/revoked grants denied; central server cannot enumerate arbitrary files or invoke shell. |
| NODE-02 | Browser-initiated local AI requests are routed to a selected paired Device Node and executed against that node's discovered local runtime; results stream to authorized browser | W-02/W-03, tenant/workspace policy, device routing | Real browser → central platform → authenticated node → local Ollama → browser stream with real CipherDB persistence; test reconnect, node loss, wrong tenant and revoke during run. |

## Agents and modes

| ID | Requirement | Dependencies | Acceptance evidence |
|---|---|---|---|
| A-01 | Router, Architect, Coder, Critic, Visualizer, Arbiter | Model capability, orchestration, policy | Versioned role contracts, permitted tools, structured success/failure and real-model contract evidence. |
| A-02 | Multi-agent orchestration; planning/decomposition | A-01, CipherDB durable state, tenant policy | Typed plan graph, budgets and authorization; isolation and deterministic scheduler tests. |
| A-03 | Checkpointing/resumability | Durable CipherDB transactions/jobs, idempotency | Crash/restart resumes committed checkpoint without duplicated side effects. |
| A-04 | Human approval and bounded autonomous execution | RBAC, capability grants, audit | Approval bound to action/scope/expiry; denied or revoked actions cannot execute; budget gates tested. |
| M-01 | CipherDuet, Handshake, autonomous/supervised modes and handoffs | A-02, policy, user-facing browser | Explicit durable mode transitions and context provenance; unauthorized handoff denied. |

## Execution and desktop

| ID | Requirement | Dependencies | Acceptance evidence |
|---|---|---|---|
| E-01 | Python execution in isolated environment | OS-specific sandbox worker, scoped Device Node grants | Disposable isolation boundary; escape, network, host file and cleanup tests on every claimed OS. Never run untrusted code in API process. |
| E-02 | Coder-Critic-Sandbox loop, traceback feedback, bounded correction | E-01, A-01, broker | Real sandbox feedback and finite retries/time; stops on success, policy or budget. |
| E-03 | Resource restrictions and execution artifacts | Worker quotas, CipherDB metadata, artifact store | CPU/memory/time/disk/output limits; artifacts hashed, authorized and retained per policy. |
| E-04 | GPU-aware scientific computation | Optional isolated packs and node hardware discovery | Real workload on declared accelerator; optional dependency absent from core; explicit fallback. |
| D-01 | Screen understanding and mouse/keyboard/app interaction (Desktop Pilot) | Permissioned Device Node OS adapter | Visible session, scoped target, cancel/stop, OS-specific E2E. |
| D-02 | Desktop Pilot permissions and audit | D-01, capabilities, central/device audit | Actor, tenant, device, scope, decision, outcome recorded; denied actions logged; no unrestricted server access. |

## Knowledge, media and Academy

| ID | Requirement | Dependencies | Acceptance evidence |
|---|---|---|---|
| K-01 | Persistent user-controlled memory | CipherDB, tenant scope, consent/retention | CRUD, provenance, inspect/export/delete; cross-tenant tests. |
| K-02 | Document ingestion, research PDF parsing, document intelligence | Scoped file grants/uploads, bounded parser workers | Source offsets/page, adversarial corpus limits, tenant-aware access. |
| K-03 | RAG, embeddings, semantic retrieval and vector storage/indexing in CipherDB | K-02, local embedder, CipherDB vector phase | Real embedding model and vector index; citations, ACL filtering, reindex/version migration and quality benchmark. No pgvector. |
| MED-01 | Image Studio, Audio Studio, Visual Engine | Selected real engines, jobs/artifacts | Typed jobs, actual outputs, provenance and capability errors. |
| MED-02 | Voice transcription/synthesis and multimodal workflows | W-05, orchestration, consent | Real end-to-end workflow, local/offline behavior and artifact lineage. |
| AC-01 | Prompt lessons, exercises, evaluation and progress | Tenant-scoped content/progress in CipherDB | Versioned rubric; progress persistence/reset/export; learner E2E. |

## Infrastructure, identity and files

| ID | Requirement | Dependencies | Acceptance evidence |
|---|---|---|---|
| I-01 | Integrated product-owned CipherDB, provisionally named CipherDB; database engine is part of CipherNode deployments | DB engineering, platform integration | Real engine startup/API/transaction/recovery suite; no PostgreSQL/SQLite/other database fallback. Scope in CipherDB specification. |
| I-02 | JWT authentication; Admin/Researcher/Analyst roles; RBAC | Organizations/memberships, identity lifecycle, tenant context | Token/session lifecycle and role/object matrix; revocation and cross-tenant denial. |
| I-03 | Audit logging, local/device storage, hardware/resource monitoring | Central + node audit contracts, CipherDB | Tenant/device-scoped durable events, content minimization, local metrics accuracy. |
| I-04 | Backups and recovery | CipherDB snapshots/WAL, artifact manifests, key policy | Consistent encrypted backup/restore and diagnostics; crash consistency evidence. |
| J-01 | Uploads, document intelligence, file management, permissioned local file access | NODE-01 capability grants, K-02, storage | Tenant-scoped upload plus explicit per-device file grant; traversal/isolation tests; no arbitrary central filesystem access. |
| J-02 | Future V2 file-OS experience | Explicit separate owner-approved V2 scope | Remains deferred; do not build into V4 absent an explicit scope correction. |
| P-01 | No mandatory external AI APIs, external customer-data logging, or external training | Egress controls, provider policy | Default-deny outbound inspection; external adapters explicit and configured; no content in external logs/training. |
| P-02 | Local inference/offline and eventual air-gapped deployment; no claim before tested | Device assets, central services, dependency closure and sync decisions | Network-disabled install and end-to-end evidence for declared profile; air-gap claim only after full dependency closure. |

## CipherDB and cross-cutting foundation (new IDs)

| ID | Requirement | Dependencies | Acceptance evidence |
|---|---|---|---|
| DB-01 | CipherDB v1 provides durable typed schemas/catalog, client protocol, transactions/concurrency, crash-safe WAL or equivalent, recovery, indexes, migrations, tenant-aware access, backup/restore and diagnostics | CipherDB specification and P1.1 engine proof | Concurrent clients, crash points, recovery, corruption detection, schema migration/rollback and tenant-isolation tests. |
| DB-02 | CipherDB roadmap adds vector storage/indexing in same product-owned engine for RAG; SQL compatibility, replication/clustering and other advanced capabilities are not assumed | DB-01, K-03 | Vector quality/perf/corruption/recovery tests in K-03; explicit ADR before any advanced capability. |

## Agent Forge (proposed requirements; future work only)

The following AF IDs record product intent and the proposal in `../architecture/agent-forge-specification.md`. They do not change existing IDs or imply implementation.

| ID | Requirement | Dependencies | Proposed phase |
|---|---|---|---|
| AF-01 | Authorized, bounded Forge create/update workflow; internet egress is default-deny and limited to that operation | Tenant roles, isolated ingestion, approved egress/source policy | P3 design; later Forge implementation after policy approval |
| AF-02 | Saved reusable Forge Instances have immutable versions and explicit publish/activation/deactivation | CipherDB versioned records, session/user activation policy | P3 design; later Forge implementation |
| AF-03 | Preserve source URLs, publishers, retrieval/effective dates, document versions, licenses and provenance | K-02 ingestion and source metadata | P3 provenance design; later Forge implementation |
| AF-04 | Tenant/workspace permissions govern Forge lifecycle, versions, retrieval and activation | ORG-01, I-02, K-03 | P1.2 identity foundation and P3 retrieval; later Forge implementation |
| AF-05 | Future Forge retrieval can use transactional CipherDB vector/index versions and identify cited sources | DB-02, K-03, vector design approval | P3 |
| AF-06 | Legal Forge metadata represents jurisdiction, authority, applicable dates, coverage gaps, conflicts, amendments and supersession | K-02 provenance, legal domain review | P3 schema design; later Forge implementation |

## State and dependency order

All requirements are planned and unimplemented; every test is NOT RUN. No exact platform, browser, runtime or DB compatibility is claimed. Dependencies: (1) threat model and CipherDB contract; (2) tenant identity, roles, memberships and authorization; (3) secure Device Node identity/pairing/outbound channel; (4) real browser-to-node Ollama workflow; (5) knowledge/media/agents/execution/desktop capabilities; (6) backups, offline synchronization and deployment acceptance. Heavy scientific/GPU dependencies remain optional. J-02 is future V2.
