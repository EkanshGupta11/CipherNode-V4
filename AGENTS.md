# CipherNode V4 — Repository Instructions

## Product source of truth

CipherNode is a multi-tenant, web-first private AI platform. The browser application is the primary interface. Each user's device runs a native cross-platform Device Node that exposes only authenticated, paired, scoped capabilities such as local model discovery, files and hardware. Future desktop automation and execution also run under Device Node permission controls. The central server must not gain unrestricted shell or filesystem access to a device.

Preserve every feature in `docs/requirements/requirements-matrix.md`, including agents, CipherDuet, Handshake, Execution Vault, Desktop Pilot, memory, RAG, media studios, Academy, security, audit, backup/recovery, offline and air-gap goals. J-02 remains future V2. Do not silently remove, simplify or mark a feature complete without evidence.

## Authoritative architecture constraints

- Proposed architecture: browser web client + central platform/control-plane server + cross-platform Device Node + integrated product-owned CipherDB.
- Organization/tenant support is foundational: users, organizations, workspaces, memberships, roles (Admin, Researcher, Analyst), invitations, device registration/revocation and strict resource isolation.
- CipherDB is the required owned database subsystem, provisionally named CipherDB. Do not use PostgreSQL, SQLite or another database as the product database or fallback. CipherDB is not implemented yet; its bounded v1 design is `docs/architecture/cipherdb-specification.md`.
- CipherDB v1 is a durable typed database API, not a PostgreSQL clone. SQL compatibility, replication/clustering and other advanced capabilities are unresolved/non-goals absent approval. Vector storage/indexing belongs in its later RAG roadmap phase.
- Preserve proposed React + TypeScript web frontend and Python/FastAPI central platform direction unless evidence finds a material blocker. Tauri is not the primary UI; an optional desktop wrapper is not assumed. Device Node implementation technology remains an open decision.
- Ollama is the initial local model adapter on paired devices. Discover runtime model IDs and capabilities; never hardcode assumed model identifiers or features.
- Heavy scientific/GPU dependencies stay optional or isolated.
- No mandatory external AI APIs, external customer-data logging, or external customer-data training. External integrations are disabled until configured and approved.
- Device Node uses authenticated outbound connections, device identity, explicit pairing/revocation and scoped capability grants. No arbitrary inbound remote-control listener.
- Untrusted code never runs in the central API process. Execution and Desktop Pilot require tested OS-specific isolation and permissions.
- Offline synchronization/conflict behavior is unresolved. Do not imply offline multi-user writes synchronize safely until a policy and tests exist.
- Do not claim Windows, macOS, Linux, browser, runtime, database, GPU or air-gap compatibility without target-specific evidence. Air-gap claims require full dependency closure and network-disabled acceptance.
- Do not create empty scaffolding. Add modules with their first real contract and vertical slice; keep central product services a modular monolith unless isolation/lifecycle evidence requires a separate worker/process.

## Security and evidence

Treat browsers, model output, files, retrieved documents, tool output and Device Node requests as untrusted. Enforce server-side tenant, workspace, principal and resource authorization on every operation. A signed token or device identity alone is not permission. Tenant context must be established from authenticated membership, not trusted client fields. Deny by default. Keep prompts and file bodies out of audit logs by default.

No secrets in source, frontend bundles, logs, prompts or fixtures. Device Node exposes no general shell or arbitrary path API. Use scoped capabilities, budgets, cancellation, visible approvals and audit. Test cross-tenant isolation adversarially.

Tests that were not run remain **NOT RUN**. Mocks may support unit tests but cannot prove a live database, Ollama, Device Node, browser workflow, sandbox or media integration. Record OS/browser/device/runtime versions for each compatibility claim.

## Required working method

Before editing, read this file and relevant docs; inspect Git status and preserve unrelated work. Identify affected requirement IDs, dependencies, acceptance evidence and unresolved owner decisions. Never invent product approvals. Do not pin versions until compatibility spikes pass. Update traceability and architecture documents with behavior changes.

For implementation, deliver one independently testable vertical slice, run its relevant checks, inspect the diff and report exact commands/results and gaps. Do not claim production readiness, security certification or air-gap support without evidence.

## Git and scope

Use a dedicated branch for each task. Never discard user changes. Do not change repository visibility/settings, alter secrets, rewrite shared history or merge a PR without explicit authorization. Do not commit generated databases, models, artifacts or secrets. J-02 is future V2 and remains deferred absent explicit owner scope change.
