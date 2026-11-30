# Testing and acceptance criteria

All criteria are prospective. No application implementation exists, and no tests were run in Phase 0. Never report a criterion passed until its evidence is attached to a build/commit and target environment.

## Evidence levels

- Unit: pure domain rules, validation, state transitions, budgets and permission decisions.
- Contract: provider, module, agent, API and event schemas validated against versioned contracts.
- Integration: real PostgreSQL/pgvector migrations; real local runtime/API where applicable; no mock substituted for claimed functionality.
- Security: adversarial authorization, path, parser, sandbox, egress, token and prompt-injection tests.
- End-to-end: packaged UI-to-backend workflows on declared OS/hardware.
- Release evidence: SBOM/licenses, reproducible build/install, offline egress capture, backup restore and supported-matrix results.

## Acceptance criteria by capability

| Area | Minimum release acceptance evidence |
|---|---|
| Conversations/streaming | Persistent thread CRUD and ordering; streamed deltas, cancellation, reconnect/failure behavior; DB integration and packaged E2E. |
| Models/Ollama | Discovery and management against supported runtime; capability negotiation; pinned contract fixture plus real-runtime smoke; missing model/runtime paths. |
| Vision/media/voice | Real selected engine/model on target device; input/output validation, permission and cancellation; artifact provenance; offline test where claimed. |
| Agents/modes | Typed role contracts; plan graph validation; approvals; mode transition/handoff; durable checkpoint/restart without duplicate side effect; budget exhaustion. |
| Execution Vault | Adversarial escape attempts and resource caps on every supported OS; no backend secret/DB access; cleanup; bounded correction; real scientific GPU test for each claimed accelerator. |
| Desktop Pilot | Permission lifecycle, screen capture scope, action confirmation, emergency stop and audit; OS-specific E2E and denied-action tests. |
| Knowledge/RAG | Corpus parsing with source spans; malformed/oversized files; ACL-filtered retrieval; embedding version migration; citation correctness and quality benchmark. |
| Academy | Versioned lesson/exercise/rubric, answer evaluation and persisted/resettable progress; full learner path. |
| Security/roles | JWT lifecycle, Admin/Researcher/Analyst permission matrix, object-level access, audit events, secret redaction and tamper policy tests. |
| Storage/files | Upload limits/type validation, safe paths, authorization, artifact hashes, retention/deletion and crash recovery. |
| Backup | Consistent DB/blob backup, checksum verification, clean-target restore and measured RPO/RTO. |
| Offline/privacy | Network-disabled workflow suite; no unconfigured AI egress; optional provider explicit configuration; packet capture confirms no customer content egress. Air-gap claim requires full deployment evidence. |
| Deployment | Clean-machine install/update/uninstall/upgrade per OS; schema migration, crash recovery, permissions and supported dependency matrix. |

## Quality gates

- Every requirement ID has an automated or documented manual acceptance procedure and owner before its implementation begins.
- CI runs formatting, static type checks, unit and contract suites. Integration/security/performance suites run on relevant changes and release candidates.
- Performance thresholds must be set after device tiers are chosen; benchmark latency, throughput, memory/disk, cancellation and concurrent jobs. No guessed targets are treated as requirements.
- Test environments distinguish fixtures from production data. No fake adapter may be used as evidence that a live integration works.
- Failures include reproducible environment and version metadata, with content redacted.
- Release claims list tested OS, CPU/GPU, runtime, model and dependency versions. Untested combinations are marked unverified.

## Phase 0 exit

This phase is complete when architecture, traceability, boundaries, data flow, security, offline/deployment, decisions and acceptance criteria documents are reviewable. It does not authorize source implementation. Before Phase 1, product decisions needed for the first vertical slice should be resolved or explicitly deferred with owner and impact.
