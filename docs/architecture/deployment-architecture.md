# Deployment architecture

Proposed initial target is a single-user desktop installation with local backend, local data and optional external local services (Ollama/PostgreSQL). Multi-user server, organization tenancy and remote clients are not assumed.

## Desktop profile

Tauri shell + bundled React SPA; backend process launched and supervised by desktop shell/service manager; PostgreSQL database `cyber-ai`; local artifact directory with restrictive OS ACLs; configured Ollama runtime. Whether PostgreSQL/Ollama are bundled, installed separately, or containerized is unresolved by OS. Avoid Docker as a mandatory consumer prerequisite unless product research validates it. A backend service must bind to loopback and authenticate the desktop client.

## Development profile

Separate frontend dev server, Tauri dev host, Python backend and developer-managed PostgreSQL/pgvector/Ollama. Compose may offer reproducible optional infrastructure, not dictate production. All ports/paths/credentials come from validated config. Seed data is test-only and never shipped as product functionality.

## Organization/air-gap profile (future deployment decision)

Potential managed local server with multiple clients, centralized identity, tenancy, backup and controlled model cache. This is a distinct threat, availability and operations profile and requires explicit ADRs. Do not stretch desktop assumptions into a server deployment without architecture review.

## Configuration and lifecycle

Validated layered config: packaged defaults → OS-protected user config → explicit environment/administrator overrides. No secrets in frontend. Startup checks DB schema, storage permissions, runtime endpoint and resource capability, then exposes degraded capabilities precisely. Migrations are versioned and backup-gated; rollback strategy must account for data migrations. Updates are signed, staged and reversible where possible; offline update bundle has integrity metadata.

## Observability and operations

Local structured logs, bounded rotation and user-controlled export; redact content. Health endpoints are loopback-only and report components/capabilities without secrets. Resource monitoring samples only necessary metrics. Backups include DB plus artifact manifest/blobs and are restore-tested. Define crash recovery, disk-full behavior, model-download interruption, process shutdown/cancellation and upgrade handling before release.

## Compatibility and packaging risk

Tauri has per-OS build prerequisites (Rust, system libraries, Windows WebView2/C++ tooling). Python native wheels, PostgreSQL extension distribution, Ollama support and GPU frameworks vary by OS/architecture. Create a CI build matrix and tested install matrix before choosing pinned versions. No deployment artifact has been built or tested in Phase 0.
