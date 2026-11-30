# System architecture

**Status:** proposed re-baseline, not implemented. Primary product is a multi-tenant web platform. The architecture is a modular monolith control plane plus cross-platform native Device Node clients and an integrated product-owned CipherDB engine.

## System shape

```text
Browser (React + TypeScript; declared supported browser matrix)
        │ HTTPS + authenticated versioned API/event stream
        ▼
Central platform (Python/FastAPI modular monolith)
  identity/tenants/workspaces • policy • conversations • orchestration
  pairing/device registry • audit • jobs • application modules
        │ trusted internal typed client
        ▼
CipherDB (integrated product-owned engine; no external DB fallback)

Browser request → platform policy/router → authenticated outbound Device Node session
                                     Device Node → local Ollama/models/files/GPU
                                     Device Node → scoped OS capabilities (later)
```

Browser is primary UI; no Tauri shell is assumed. Device Node is required for local capabilities and runs on Windows, macOS and Linux from the beginning of product scope. A separate desktop UI wrapper is optional and requires a separate decision. Platform-to-node control uses an authenticated outbound channel opened by the node; no arbitrary inbound remote-control ports. The central platform cannot enumerate arbitrary local paths, launch arbitrary shell commands or acquire broad desktop access.

## Modular monolith boundaries

One central platform application/deployment unit contains API/composition, identity and organization management, authorization, conversations, model routing, jobs/orchestration, files metadata, audit, policy and administration as bounded modules. CipherDB is a distinct owned engineering subsystem integrated into that deployment, not a third-party DB service. Isolated workers and Device Nodes are justified process boundaries for hostile code, platform access or local runtime lifecycle—not a fleet of domain microservices.

## Trust and network boundaries

- Browser → platform: authenticated sessions/tokens, CSRF/origin protection, tenant context derived from membership. Client-supplied tenant IDs are selectors only and always reauthorized.
- Device Node → platform: outbound mutually authenticated/device-bound session; pair/approve/rotate/revoke identity; per-device short-lived scoped capability grants; heartbeat and command IDs; request/response/event correlation and cancellation.
- Platform → device: messages only on the node's authenticated outbound session. Each operation names capability, tenant/workspace/principal, resource handle, scope, expiry and budget. Node validates local policy and user consent. Never offer arbitrary filesystem path or shell RPC.
- Node → local Ollama: local configured endpoint, discovery and capability negotiation. Never assume model IDs/capability by name; never expose the Ollama management API remotely.
- Platform → CipherDB: typed client API, authorized tenant context and bounded operations. Browser and Device Node never receive DB credentials or raw DB protocol access.
- Device-local files/models/cache remain on device unless the user explicitly selects an upload/sync operation with clear destination and policy.

## Data ownership principles

Central CipherDB is authoritative for organizations, users, memberships, workspaces, role grants, invitations, device registration/revocation, conversation metadata/messages intended for cross-device browser continuity, orchestration/job state, audit, file metadata, memory/knowledge metadata, index metadata and backup manifests. Tenant-owned objects carry tenant/workspace ownership and server-enforced ACLs.

Device Node owns local model inventory/runtime facts, local file bytes, scoped file handles, device hardware facts, transient caches, local execution/media artifacts until explicitly uploaded, and device-side permission/audit events pending policy-approved sync. Never silently copy a whole local directory or customer content to central storage. Exact retention/sync choices remain unresolved.

## Compatibility and implementation state

No target OS, browser, Device Node framework, central Python version, API protocol, CipherDB format or dependency versions are pinned. No compatibility or runtime test has been run. Cross-platform/browser support is required from the start and must be proven for each declared matrix. Tauri is not the primary UI direction. Existing documentation references to PostgreSQL/pgvector are superseded by this re-baseline; CipherDB is required and is not yet implemented.

## Growing repository layout

```text
apps/web/                 # React/TS browser client (first web slice)
platform/                 # FastAPI modular monolith and owned domain modules
device-node/              # cross-platform native node and capability adapters
cipherdb/                 # product-owned database engine/client/catalog/recovery
workers/                  # only isolated parser, execution or media workers as needed
tests/                     # grows with unit/contract/integration/security/E2E slices
docs/{requirements,architecture,decisions,roadmap,testing}/
```

This is a logical proposal, not permission to create scaffolding. Add packages only with a real contract and vertical slice. Optional desktop UI, SQL compatibility, replication and clustering are not assumed.
