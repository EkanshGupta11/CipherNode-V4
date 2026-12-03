# Re-baselined implementation roadmap

**Proposal only. No phase is approved or implemented.** Central platform is multi-tenant/web-first from its first slice; Windows, macOS and Linux Device Nodes and declared cross-platform browsers are target scope from the beginning, not a Windows-first product. Each phase has dependencies, deliverables, tests, acceptance and a stop/go gate. All evidence status currently NOT RUN.

## Phase 1: architecture proof and end-to-end foundation

| Milestone | Requirement IDs | Dependencies | Deliverables | Tests and acceptance gate |
|---|---|---|---|---|
| P1.1 CipherDB engine proof and contract | I-01, DB-01 (DB-02 vector API contract reserved) | PD-04/05 proof approval; DB spec; threat model | Real engine spike, typed client contract, on-disk/journal/concurrency design recommendation, schema/catalog/migration/recovery/diagnostics contract; integrated build plan | Concurrent client tests; kill/crash matrix; recovery and corruption detection; transaction and migration contract; tenant-context denial. Gate: no data-loss on acknowledged commit in declared tests, owner chooses design. NOT RUN. |
| P1.2 Multi-tenant web platform and identity | ORG-01, I-02, I-03 baseline, W-01 foundation, P-01 | P1.1 API contract; PD-02/07/08/10; browser/security spike | Browser login, org/workspace/membership/invite/role model, tenant-aware API and CipherDB access, audit envelope; hosted/self-hosted configs use same modules | Two orgs, multiple users/roles, invitation lifecycle; exhaustive tenant isolation and browser auth/CSRF tests; real CipherDB. Gate: zero cross-tenant access and all denied paths audited. NOT RUN. |
| P1.3 Cross-platform Device Node and secure pairing | NODE-01 | P1.2; PD-03/09; native signing/key-storage/channel spikes on Windows/macOS/Linux | Device identity, user-visible pairing, registration, outbound authenticated channel, capability registry, revoke/rotate; no arbitrary inbound port | OS-specific build/pair/revoke/replay/expiry/capability tests across all three OS targets; network scan proves no arbitrary listener; node cannot access ungranted file/shell. Gate: evidence on each declared OS. NOT RUN. |
| P1.4 Browser-to-device real local AI workflow | W-02/W-03 complete for discovery + chat, NODE-02, W-01 persistence, P-01 | P1.1–P1.3; PD-12; Ollama/API/browser stream spike | Browser conversation routes through central policy to paired Node, discovers actual Ollama model/capability, streams actual local inference and persists in CipherDB | Real model/runtime and DB; stream/cancel/reconnect/node loss/revoke; two-tenant isolation during node routing; no hardcoded model IDs or mock completion. Gate: full real E2E. NOT RUN. |
| P1.5 Integrated multi-OS and tenant-isolation acceptance | All P1 IDs plus NODE-01/NODE-02/ORG-01 | P1.1–1.4; PD-02/03; CI/device/browser matrix | Release-candidate proof matrix and residual-risk report | Complete browser matrix × Windows/macOS/Linux Node matrix for relevant flows; concurrent/crash/recovery CipherDB; cross-tenant adversarial suite; self-hosted deploy; hosted control-plane deployment proof as scoped. Gate: all required combinations pass or explicitly remain unsupported (owner approval required); NOT RUN. |

## Later dependency-ordered phases

| Phase | Requirement IDs | Dependencies and deliverables | Tests / gate |
|---|---|---|---|
| P2 Workspace and multimodal | W-04, W-05, W-06, W-07 (local operation only), MED-01, MED-02 | P1 identity/node/artifact contracts; PD-13 engine choices; real image/voice engines and typed jobs | Real selected engines on all claimed device OSs, capability denial, permissions, cancellation, provenance, offline behavior; NOT RUN. |
| P3 Files, memory, documents and RAG | J-01, K-01, K-02, K-03, DB-02; AF-01..AF-06 design mapping | P1 tenant/CipherDB; P2 file flows as needed; parser/embedding spikes; add vector storage/indexing inside CipherDB; Forge implementation remains separately scoped and approval-dependent | Real parser/embedder; malicious PDF limits; source/page citations; ACL-filtered retrieval, vector concurrency/recovery/reindex, tenant isolation; AF metadata/provenance schema design only; NOT RUN. |
| P4 Agents, orchestration and modes | A-01, A-02, A-03, A-04, M-01 | P1 durable state/policy; PD-16; roles, mode semantics, approvals and checkpoints | Agent contract with real models where claimed; budget/policy tests; crash-resume/idempotency; handoff and approval E2E; NOT RUN. |
| P5 Execution Vault and constrained workers | E-01, E-02, E-03 | P4 agent contracts; PD-14; choose/test sandbox independently for Windows/macOS/Linux | Escape, network/host isolation, resource/time limits, crash cleanup, bounded self-correction and artifacts on each supported OS; NOT RUN. |
| P6 Desktop Pilot | D-01, D-02 | P1 device identity/audit; PD-15; OS permission APIs | Scoped screen capture/input, visible approval/cancel, audit, no server shell/path access; per-OS adversarial E2E; NOT RUN. |
| P7 Optional scientific/GPU packs | E-04 | P5 resource broker; supported hardware and spike | Real scientific workload on every claimed GPU/CPU target; base node/platform runs without packs; NOT RUN. |
| P8 Academy | AC-01 | P1 tenant identity/CipherDB; PD-19 | Versioned lessons/rubrics/progress, role isolation, reset/export and learner E2E; NOT RUN. |
| P9 Backups, offline/sync policy and release profiles | I-04, I-03 complete, W-07 full, P-02, P-01 complete | CipherDB snapshots/journal; PD-06/10/11/17/18; hosted/self-hosted packaging and offline closure | Real restore, corruption/diagnostics, offline workflows, conflict/revocation behavior as approved, egress inspection, clean installs; air-gap only after full gate. NOT RUN. |
| P10 Future V2 file OS | J-02 only | Separate owner-approved scope and security ADR | Explicitly deferred; no V4 implementation or acceptance assertion. |

## Complete requirement traceability

Requirement IDs mapped in the phases above: W-01 P1.2/P1.4; W-02 P1.4; W-03 P1.4; W-04/W-05/W-06/W-07 P2/P9; ORG-01 P1.2/P1.5; NODE-01 P1.3/P1.5; NODE-02 P1.4/P1.5; A-01/A-02/A-03/A-04/M-01 P4 (A-01/A-02 support P5); E-01/E-02/E-03 P5; E-04 P7; D-01/D-02 P6; K-01/K-02/K-03 P3; MED-01/MED-02 P2; AC-01 P8; I-01/DB-01 P1.1; I-02 P1.2; I-03 P1.2/P9; I-04 P9; J-01 P3; J-02 P10 future only; P-01 P1.2/P1.4/P9; P-02 P9; DB-02 P1.1 contract and P3 vector implementation; AF-01..AF-06 P3 design mapping and later approval-dependent Forge implementation. **Unmapped IDs: none.** Existing requirement IDs are unchanged; ORG/NODE/DB IDs are additions from the corrections.

Every phase must record approved scope, requirement IDs, exact compatibility matrix, migrations/rollback, commands and evidence. Any criterion not run remains NOT RUN. No phase implies compatibility on an untested browser, OS, node, model, DB format or deployment profile.

## Repository growth rule

Start with only real contracts and implementations needed for P1.1–P1.4: web app, central modular platform, Device Node, CipherDB, relevant tests and docs. Add feature modules for knowledge, studios, agents, execution and Academy as their phases begin. No empty directory trees or monolithic files.
