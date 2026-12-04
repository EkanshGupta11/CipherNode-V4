# Deployment architecture

Proposed profiles share a browser client, headless Python/FastAPI modular central platform, integrated product-owned CipherDB, optional outbound-authenticated Device Nodes and tenant-aware authorization. No deployment artifact exists. Compatibility is tracked separately for central server OS, browser client OS/browser, and optional Device Node OS; none is inferred from another.

## Hosted multi-tenant profile

Operator runs central web/API control plane and CipherDB as one managed product deployment boundary (process separation may be chosen for recovery/isolation). Browser clients connect over secure web transport. Organizations, users, memberships, workspaces, jobs, audit and shared conversation records are centrally managed. Device Nodes establish authenticated outbound sessions; no inbound device ports. Per-tenant quotas, resource limits, backup/restore, retention/deletion, residency, key management, availability and service isolation are required. Customer files/local models remain on the device unless explicitly uploaded. Hosted operations must not log customer data externally or use it for training.

## Self-hosted multi-tenant profile

The organization runs the central host headlessly as a background service on a Mac mini or Mac Studio (macOS ARM64 is the initial server target). No monitor, GUI session, or user desktop login is required. The integrated CipherDB directory is owned by exactly one central process and is never shared with browser clients or independent workers. Users access the same browser application from Windows, macOS or Linux clients over authenticated HTTPS; those client operating systems do not imply corresponding server support. The host can serve multiple organizations/users. The optional Device Node is installed only for local model/hardware/file capabilities. No PostgreSQL/SQLite or customer-managed DB fallback.

## Device Node profile

Optional native Device Node targets Windows, macOS and Linux for local capabilities. It holds a device identity, paired organization/user association, capability grants, local runtime inventory, local file handles and resource facts. It opens outbound authenticated sessions; revocation shuts down grants/sessions. It exposes no arbitrary inbound remote control. It is not needed for ordinary browser access. Tauri-based desktop UI is not required. Exact Node language, signing, update channel, sandbox and OS permission APIs remain open and need per-OS spikes; compatibility is not verified.

## Central versus local persistence

CipherDB holds central identity/tenant/workspace/conversation/job/audit/metadata data. Device stores local model assets, file bytes, local capability state and transient artifacts until explicitly uploaded. The platform does not gain unrestricted device filesystem or shell access. Offline queue/conflict semantics remain unresolved and must be approved before sync claims.

## Lifecycle and operations

Validated configuration separates hosted operator secrets from browser and node data. Startup checks CipherDB catalog/format/recovery status, app schema migration, storage, node channel and runtime capabilities. CipherDB backup/restore and integrity diagnostics are product components. Signed, staged updates need rollback and schema compatibility. Health/metrics disclose missing services without customer content. Define quotas, noisy-neighbor controls, tenant deletion, key recovery, disaster recovery and migration before production release.

The headless startup/readiness/shutdown, HTTPS boundary, one-owner lifecycle, backup boundary, and proposed `launchd`/`systemd` requirements are specified in `p1-1-2-central-host-and-db-owner.md`. No service unit, installer, reverse proxy, TLS automation, or service-manager integration is built or tested here.

## Compatibility gates

Declare supported browser versions separately from server OS and optional Device Node OS. Initial self-hosted server target is macOS ARM64; Linux is a server compatibility target; Windows is the present development/CI OS. Test browser ↔ platform from Windows/macOS/Linux clients, platform ↔ CipherDB on each claimed server OS, and optional node ↔ host per node OS independently and end-to-end. macOS/Linux headless operation and service managers are **NOT RUN**. Test hosted/self-hosted installs and upgrades before support claims.
