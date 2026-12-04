# Acceptance criteria and evidence policy

Product acceptance tests/builds are **NOT RUN** unless an experimental proof is explicitly recorded in its phase report. This document specifies future product evidence, not outcomes. Tests must use real integrations where functionality is claimed.

## Evidence levels

- Unit/property: typed domain invariants, policy, journal and state transitions.
- Contract: browser API, Device Node protocol, CipherDB client/catalog and provider schemas.
- Integration: real CipherDB and Ollama runtime; no fake database/model success.
- Security: adversarial tenant isolation, auth, pairing/revocation, capability, file, protocol and sandbox attacks.
- End-to-end: browser → central platform → Device Node → local runtime → CipherDB across declared browser/OS matrix.
- Release: hosted/self-hosted deploy, migration, backup/restore, offline/egress, SBOM/license and supported compatibility evidence.

## Acceptance matrix

| Area | Required evidence |
|---|---|
| Web workspace W-01/W-02 | Browser CRUD, persistence, real streamed response, cancellation/disconnect/reconnect, thread ownership; actual CipherDB integration. |
| Ollama W-03/W-04 | Paired node discovers real runtime models/capabilities; generation/vision only where capability exists; model ID not hardcoded. |
| Organization/identity ORG-01/I-02 | Two organizations, multiple users, roles, workspaces, membership/invite lifecycle, revocation; exhaustive cross-tenant API/stream/job/search/artifact tests. |
| Device Node NODE-01/NODE-02 | Windows/macOS/Linux pairing and authenticated outbound channel; no inbound control port; capability scope, local consent, revoke and real browser-to-node model stream. |
| CipherDB I-01/DB-01/DB-02 | Real typed transactions, concurrent clients, crash matrix, recovery, corruption detection/repair, migration, tenant isolation, backup/restore; vector tests in RAG phase. |
| Knowledge/memory K-01..K-03/J-01 | Real parser and embedding, page offsets/citations, tenant-filtered retrieval, vector index/version changes, hostile input limits, user-controlled memory and scoped file grants. |
| Agents/modes A-01..A-04/M-01 | Versioned role contracts, budgets, approvals, handoffs, checkpoints, restart/idempotency and policy denial. |
| Execution/Desktop E-01..E-04/D-01/D-02 | OS-specific sandbox escape/resource tests; no code in API; visible device grants, cancel, audit, no broad shell/path access; real GPU workload for claimed accelerator. |
| Media/Academy MED-01/MED-02/AC-01 | Selected real engines, artifact provenance, offline/device permissions; rubric and learner progress tests. |
| Audit/privacy/backups I-03/I-04/P-01 | Tenant/device audit attribution; redaction; no default egress; real backup+restore and deletion/retention evidence. |
| Offline/air gap W-07/P-02 | Per-profile network-disabled workflows and dependency closure; air-gap only after install, egress, reboot, restore and update-custody acceptance. |
| Deployment/browser compatibility | Hosted and self-hosted lifecycle, supported browser matrix, Device Node OS matrix, CipherDB packaging, upgrades and recovery. |

## CipherDB-specific test gates

Run deterministic serialization/schema/property tests; concurrent clients and conflicting writes; kill process at journal/catalog/index/migration/snapshot boundaries; restore acknowledged commits; detect truncated or corrupted pages/indexes/journal; rebuild indexes; validate protocol errors and bounds; two-tenant same-key access attempts; backup/restore; migration crash/retry. Define performance targets only after workload/tenant/device tiers are approved. All NOT RUN.

P1.1.1's isolated prototype evidence is reported separately in `../architecture/cipherdb-p1-1-1-test-report.md`; it does not satisfy product integration, OS matrix, power-loss, production catalog, or release gates. Its experimental contract includes one writable owner, WAL-committed catalog changes, additive-only schema migration, point-read validation and conservative table-epoch equality-query validation. Unsupported physical formats fail closed. Process-crash and injected-failure outcomes remain prototype evidence only.

P1.1.2 central-host/owner contract is specified in `../architecture/p1-1-2-central-host-and-db-owner.md` and `../architecture/cipherdb-client-boundary.md`. It recommends one in-process CipherDB owner per central platform process and forbids independent worker opens. P1.2.1 (`../architecture/cipherdb-p1-2-1-boundary-design.md`, `../architecture/cipherdb-p1-2-1-test-report.md`) adds experimental scoped idempotency, `TrustedContextIssuer`/`CipherDBClient`/`ScopedSession`, monotonic deadlines, and cooperative cancellation to the Windows prototype (41/41 Windows prototype tests passing). This remains experimental prototype evidence only: product identity, FastAPI host, browser client, headless service-manager, macOS ARM64, and Linux compatibility remain **NOT RUN**.

## First vertical slice release gate

Must include two organizations, multiple users and all three roles exercised, browser login, workspaces and invite/membership policy sufficient for those tests, device pairing/revocation, a real paired node discovering local Ollama models, browser-initiated real streamed inference through that node, and persistence in real CipherDB. Run E2E + tenant isolation + device channel/security + CipherDB concurrent/crash/recovery tests on declared matrix. No mock-only success. Detailed evidence in `../roadmap/first-vertical-slice.md`.

## Claim policy

Record exact source commit, OS, browser, hardware, DB format/protocol version, node/runtime/model and test commands. Untested matrices remain unverified. Unit mocks do not prove external integration. Do not claim CipherDB reliability, multi-OS compatibility, GPU support, offline sync or air-gap support without applicable evidence.
