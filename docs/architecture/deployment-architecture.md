# Deployment architecture

Proposed profiles share browser client, Python/FastAPI modular central platform, integrated CipherDB, outbound authenticated Device Nodes and tenant-aware authorization. No deployment artifact or compatibility matrix exists yet.

## Hosted multi-tenant profile

Operator runs central web/API control plane and CipherDB as one managed product deployment boundary (process separation may be chosen for recovery/isolation). Browser clients connect over secure web transport. Organizations, users, memberships, workspaces, jobs, audit and shared conversation records are centrally managed. Device Nodes establish authenticated outbound sessions; no inbound device ports. Per-tenant quotas, resource limits, backup/restore, retention/deletion, residency, key management, availability and service isolation are required. Customer files/local models remain on the device unless explicitly uploaded. Hosted operations must not log customer data externally or use it for training.

## Self-hosted multi-tenant profile

Organization operates the same central modules and integrated CipherDB in its own environment; users access browser UI through its declared network boundary. Device Nodes connect outbound to the configured self-hosted endpoint. Model/assets may be provisioned locally or on-device. Tenant and user management is still foundational; self-hosted does not mean single-user. Package includes CipherDB and admin diagnostics/backup/restore. No PostgreSQL/SQLite or customer-managed DB fallback.

## Device Node profile

Native, cross-platform node runs on Windows, macOS and Linux from beginning of supported product scope. It holds a device identity, paired organization/user association, capability grants, local runtime inventory, local file handles and resource facts. It opens outbound authenticated sessions; revocation shuts down grants/sessions. It exposes no arbitrary inbound remote control. Tauri-based desktop UI is optional and not required. Exact Node language, signing, update channel, sandbox and OS permission APIs remain open and need per-OS spikes.

## Central versus local persistence

CipherDB holds central identity/tenant/workspace/conversation/job/audit/metadata data. Device stores local model assets, file bytes, local capability state and transient artifacts until explicitly uploaded. The platform does not gain unrestricted device filesystem or shell access. Offline queue/conflict semantics remain unresolved and must be approved before sync claims.

## Lifecycle and operations

Validated configuration separates hosted operator secrets from browser and node data. Startup checks CipherDB catalog/format/recovery status, app schema migration, storage, node channel and runtime capabilities. CipherDB backup/restore and integrity diagnostics are product components. Signed, staged updates need rollback and schema compatibility. Health/metrics disclose missing services without customer content. Define quotas, noisy-neighbor controls, tenant deletion, key recovery, disaster recovery and migration before production release.

## Compatibility gates

Declare browser matrix and OS targets; test browser ↔ platform, platform ↔ CipherDB, node outbound channel and local Ollama independently and end-to-end on Windows/macOS/Linux. Test hosted and self-hosted install/upgrade. No OS/browser/engine/database compatibility claim is made yet. Version pinning waits for reproducible spikes.
