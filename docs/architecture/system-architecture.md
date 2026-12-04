# System architecture

**Status:** proposed architecture; central host boundary specified in P1.1.2 but not implemented. Primary product is a multi-tenant web platform. The architecture is a headless modular-monolith control plane plus cross-platform native Device Node clients and integrated product-owned CipherDB.

## System shape

```text
Browser on Windows/macOS/Linux (React + TypeScript; browser matrix to be declared)
        │ HTTPS + authenticated versioned API/event stream
        ▼
Headless central platform (Python/FastAPI modular monolith; macOS ARM64 initial host target)
  identity/tenants/workspaces • policy • conversations • orchestration
  pairing/device registry • audit • jobs • application modules
        │ trusted internal typed client
        ▼
CipherDB (integrated product-owned engine, one process owner; no external DB fallback)

Browser request → platform policy/router → authenticated outbound Device Node session
                                     Device Node → local Ollama/models/files/GPU
                                     Device Node → scoped OS capabilities (later)
```

The browser is the primary UI; ordinary use requires no native GUI, monitor, interactive desktop session, or Device Node. The central host runs headlessly as a background service and serves users over authenticated HTTPS. Device Node is optional for local capabilities and runs on Windows, macOS and Linux as those targets are implemented and tested. A separate desktop UI wrapper is not required. Platform-to-node control uses an authenticated outbound channel opened by the node; no arbitrary inbound remote-control ports. The central platform cannot enumerate arbitrary local paths, launch arbitrary shell commands or acquire broad desktop access.

## Modular monolith boundaries

One central platform application/deployment unit contains API/composition, identity and organization management, authorization, conversations, model routing, jobs/orchestration, files metadata, audit, policy and administration as bounded modules. CipherDB is a distinct owned engineering subsystem integrated into that deployment, not a third-party DB service. Isolated workers and Device Nodes are justified process boundaries for hostile code, platform access or local runtime lifecycle—not a fleet of domain microservices.

## Trust and network boundaries

- Browser → platform: authenticated sessions/tokens, CSRF/origin protection, tenant context derived from membership. Client-supplied tenant IDs are selectors only and always reauthorized.
- Device Node → platform: outbound mutually authenticated/device-bound session; pair/approve/rotate/revoke identity; per-device short-lived scoped capability grants; heartbeat and command IDs; request/response/event correlation and cancellation.
- Platform → device: messages only on the node's authenticated outbound session. Each operation names capability, tenant/workspace/principal, resource handle, scope, expiry and budget. Node validates local policy and user consent. Never offer arbitrary filesystem path or shell RPC.
- Node → local Ollama: local configured endpoint, discovery and capability negotiation. Never assume model IDs/capability by name; never expose the Ollama management API remotely.
- Platform → CipherDB: one in-process typed client instance is recommended for P1.2; authorized tenant context and bounded operations. The database directory is private to the central service identity. Browser and Device Node never receive DB credentials, file paths, or raw DB protocol access. Do not let independent application workers open the same directory.
- Device-local files/models/cache remain on device unless the user explicitly selects an upload/sync operation with clear destination and policy.

## Data ownership principles

Central CipherDB is authoritative for organizations, users, memberships, workspaces, role grants, invitations, device registration/revocation, conversation metadata/messages intended for cross-device browser continuity, orchestration/job state, audit, file metadata, memory/knowledge metadata, index metadata and backup manifests. Tenant-owned objects carry tenant/workspace ownership and server-enforced ACLs.

Device Node owns local model inventory/runtime facts, local file bytes, scoped file handles, device hardware facts, transient caches, local execution/media artifacts until explicitly uploaded, and device-side permission/audit events pending policy-approved sync. Never silently copy a whole local directory or customer content to central storage. Exact retention/sync choices remain unresolved.

## Compatibility and implementation state

Server OS, browser-client OS, and optional Device Node OS are separate compatibility dimensions. macOS ARM64 is the initial central-server target; Linux is a server architecture target; Windows is the current development and validation host. Windows/macOS/Linux browsers accessing a Mac-hosted instance are client compatibility cases, not server OS support claims. No browser or central-server compatibility is verified here; Device Node is optional and not implemented. See `p1-1-2-central-host-and-db-owner.md` for the recommended one-process owner and headless lifecycle, and `cipherdb-client-boundary.md` for the trusted access contract. No Python runtime, API protocol, CipherDB production format or dependency versions are pinned. Tauri is not the primary UI direction. External databases remain prohibited.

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
