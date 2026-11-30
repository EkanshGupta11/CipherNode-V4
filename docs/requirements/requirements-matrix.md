# CipherNode V4 requirements traceability

Phase 0 baseline, 2026-11-30. This matrix records scope, dependencies, and acceptance evidence. Nothing in this document claims implementation or test completion. “Planned” means architectural intent only; all capabilities are currently unimplemented.

## Requirement matrix

| ID | Requirement | Owning subsystem(s) | Dependencies | Acceptance criteria / evidence |
|---|---|---|---|---|
| W-01 | Conversational interface, persistent conversations and threads | Workspace UI; conversation domain; persistence | Identity, database, API | Create, rename, list, reopen, and delete a thread; messages and ordering survive restart; integration test against real supported DB. |
| W-02 | Streaming responses | API; inference adapter; UI | Model runtime, conversation persistence | Tokens/events arrive incrementally; cancel terminates generation; disconnect/reconnect semantics documented and tested. |
| W-03 | Local model discovery, management, switching/configuration; Ollama | Model catalog/adapter; UI | Ollama local endpoint and model installation | Discover installed models; expose supported capabilities/options; switch model; unavailable runtime reports actionable state. Contract tests against supported Ollama version; no invented model IDs. |
| W-04 | Multimodal inference, vision/image understanding | Multimodal; model adapter; file store | Model-specific capability metadata, file validation | Image passed only to compatible model; unsupported input rejected clearly; test with pinned, licensed fixture/model on declared hardware. |
| W-05 | Voice interaction | Audio Studio; multimodal; model/runtime adapters | Speech recognition and synthesis engines selected later | Record/import, transcribe, synthesize, play; offline behavior verified for chosen engines; no claim until fixtures and devices tested. |
| W-06 | Image editing | Image Studio | Image backend/model, artifact store | Edit request produces an actual derived artifact, provenance and parameters recorded; capability depends on explicitly selected engine. |
| W-07 | Offline-first operation | Packaging, local runtime, storage, update policy | All critical dependencies staged locally | Core workflows run with network physically/OS disabled after provisioning; network-denial test and dependency inventory. |
| A-01 | Router, Architect, Coder, Critic, Visualizer, Arbiter | Agent subsystem | Model capability registry, orchestration, policy | Each role has explicit input/output schema, allowed tools and failure path; contract tests per role. |
| A-02 | Multi-agent orchestration; planning/decomposition | Orchestration | Agent contracts, budgets, event log | A plan is represented as typed steps/dependencies; scheduler enforces budgets and authorization; deterministic orchestration tests. |
| A-03 | Checkpointing/resumability | Orchestration; persistence | Durable run state, artifact store | Stop/restart resumes from last committed checkpoint without duplicate side effects; crash-recovery integration test. |
| A-04 | Human approval and autonomous execution | Policy; modes; execution broker | RBAC, permission scopes, audit | Gated actions wait for approval; autonomous mode uses bounded grants; denied/expired approvals cannot execute; policy tests. |
| M-01 | CipherDuet, Handshake, autonomous modes; supervised execution; handoffs | Modes; orchestration; UI | Run state, policy, agent contracts | Mode transitions are explicit and durable; handoff preserves context and provenance; unauthorized transition denied. |
| E-01 | Python execution in isolated environment | Execution Vault; sandbox | Isolation primitive, runtime images, resource limits | Execute allowed program in disposable isolation; verify filesystem/network/process boundaries and cleanup. Isolation choice must pass threat-model review. |
| E-02 | Coder-Critic-Sandbox loop; traceback feedback; bounded self-correction | Execution Vault; agents | E-01, A-01 | Each correction consumes a finite configured attempt/time budget; sandbox result/traceback is the only feedback; loop stops on success, budget, or policy. |
| E-03 | Resource restrictions and artifacts | Sandbox; artifact store; resource manager | OS/container/job controls, quotas | CPU, memory, time, disk and output caps enforced; artifacts have hashes, ownership, expiry/retention policy. |
| E-04 | GPU-aware scientific computation | Resource manager; Python runtime | Hardware discovery, compatible optional GPU stack | Detect/report usable accelerator; run declared scientific workload on supported hardware; fallback is explicit, not silently claimed. |
| D-01 | Screen understanding, mouse/keyboard, desktop/app interaction | Desktop Pilot | OS-specific capture/input adapters; permission broker | User grants scoped session; actions visible, cancellable and audited; OS matrix tests; capture/input permissions tested. |
| D-02 | Desktop Pilot permission system and audit trail | Security policy; audit; UI | Identity, durable audit | Every sensitive action has actor, scope, decision, target and outcome; denied actions logged; audit tamper controls evaluated. |
| K-01 | Persistent memory | Memory domain | Consent/retention policy, storage | Create/read/update/delete with source and scope; user can inspect/export/delete; tenancy boundaries tested. |
| K-02 | Document ingestion, research PDF parsing, document intelligence | Ingestion; document intelligence | Upload/file store, parsers, resource quotas | Parse supported formats/PDFs with page/source offsets; malformed and adversarial files bounded; parser corpus tests. |
| K-03 | RAG, embeddings, semantic retrieval, vector DB | Retrieval; embedding adapter; PostgreSQL/pgvector | Chunking/versioning, model runtime, DB extension | Indexed content is retrievable with source citations; model/dimension changes trigger versioned reindex policy; retrieval quality evaluation set. |
| AC-01 | Prompt lessons, interactive exercises, evaluation, progress | Academy | Content schema, persistence, evaluator | Lessons/exercises have versioned rubrics; progress persists and can be reset/exported; rubric tests and learner-flow E2E. |
| MED-01 | Image Studio, Audio Studio, Visual Engine | Studios; multimodal; artifacts | Engine adapters and resource policy | Each studio operation produces a typed job and real artifact/result; unsupported engines clearly unavailable; end-to-end fixtures. |
| MED-02 | Voice transcription/synthesis and multimodal workflows | Audio Studio; orchestration | Speech models/devices, permissions | Workflow chains typed inputs/outputs and records consent/provenance; local/offline acceptance tested for selected engines. |
| I-01 | PostgreSQL, pgvector, DB `cyber-ai` | Database adapter/migrations | Installable compatible Postgres + extension | Fresh install creates/connects to database named `cyber-ai`; migrations and restore verified; extension version recorded. |
| I-02 | JWT authentication; Admin, Researcher, Analyst; RBAC | Authentication/authorization | Key management, identity store | Token expiry/rotation/revocation and role/permission matrix tested; least privilege for all endpoints/tools. |
| I-03 | Audit logging, local storage, hardware/resource monitoring | Security audit; storage; resource manager | OS adapters, retention config | Audit events durable and local; storage paths/quotas configurable; monitors disclose missing metrics and do not leak content. |
| I-04 | Backups and recovery | Backup subsystem | DB and artifact stores, key policy | Consistent backup restores DB plus referenced artifacts; recovery-point and recovery-time objectives agreed and measured. |
| J-01 | Uploads, document intelligence, file management, local file access | File service; ingestion; desktop shell | Permission broker, storage | Upload validation, CRUD, scoped local access and path traversal protections tested; source files preserved unless user authorizes mutation. |
| J-02 | Future V2 file OS experience | Product boundary | J-01 and user research | Explicitly future; define UX/security ADR before implementation; no V2 behavior assumed in V4. |
| P-01 | No mandatory external AI APIs; no external customer-data logging/training | Egress policy; adapters; telemetry | Network policy, dependency review | Default install makes no AI/API egress; tests/packet inspection verify; external adapters disabled until explicit configuration. |
| P-02 | Local inference and air-gapped deployment; do not claim before testing | Packaging; runtime; supply chain | Offline artifacts, license and update process | Reproducible offline install succeeds on documented target; network-disabled acceptance suite passes; evidence attached to release. |

## State and scope controls

- Current state: **planned**, not implemented. No functionality has test evidence yet.
- Verify exact runtime, model, parser, speech, image-editing and isolation compatibility at the implementation milestone where a target OS/hardware matrix is chosen.
- Every feature change must retain its requirement ID and acceptance evidence. Deferrals require an explicit decision and must not be silently represented as delivered.
- Product scope is intentionally broad. Work should be delivered in vertical slices after Phase 0 approval; Phase 0 itself creates documentation only.

## Dependency order (high level)

1. Platform/build targets and threat model → configuration, storage and identity foundations.
2. Database/migrations and artifact storage → conversations, audit, memory, jobs and checkpoints.
3. Model capability/provider ports → chat/streaming → multimodal and agent roles.
4. Authorization/approval and durable orchestration → modes, agents, resumability and autonomous execution.
5. Permission broker and tested isolation → Execution Vault and Desktop Pilot.
6. File ingestion and parsers → chunking/embedding/versioned index → RAG and research workflows.
7. Engine adapters and artifact lifecycle → studios and multimodal workflows.
8. Academy, monitoring, backup/restore and packaging integrate with foundations; offline acceptance gates release claims.

Cross-cutting dependencies: all tool execution depends on identity, policy, budgets, cancellation and audit. All generated content depends on provenance and retention. All offline claims depend on the whole shipped dependency set, not just inference.
