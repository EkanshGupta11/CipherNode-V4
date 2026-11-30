# System architecture

Status: Phase 0 proposal; no implementation exists. Target: a modular monolith with explicit subsystem ports and one deployable backend process, not a fleet of microservices.

## Context and shape

```text
React + TypeScript (Vite SPA) in Tauri 2 WebView
        │ typed HTTPS/loopback API + event stream
        ▼
Python/FastAPI modular monolith
  API → application use cases → domain modules → ports
                       │ adapters
          ┌────────────┼─────────────┐
          ▼            ▼             ▼
 PostgreSQL        local artifact   Ollama/local engines
 cyber-ai +        store            (optional, configured)
 pgvector
```

Tauri owns desktop lifecycle, narrowly scoped OS integrations and secure frontend capabilities. The Python service owns product rules, persistence and orchestration. React owns presentation and local interaction state. Database, runtime and OS capabilities are accessed through adapters, never directly from domain logic. A separate process for inference (Ollama) or database is an infrastructure dependency, not a CipherNode microservice.

## Architectural rules

1. Modules own their tables/schema migrations and public application interfaces. Cross-module access uses declared interfaces/events, not peer-table writes.
2. Domain code does not import FastAPI, Tauri, a model SDK, SQL driver, or platform automation library.
3. Application use cases authenticate, authorize, establish a transaction/idempotency boundary, invoke domain services and emit typed events.
4. External adapters are capability-negotiated, optional, configured, observable, and fail closed for sensitive operations.
5. Durable jobs use persisted state, leases and checkpoints; in-process queues are wake-up optimizations only.
6. API contracts are versioned and generated/validated from schemas. SSE or WebSocket selection is an implementation ADR; cancellation and replay semantics are mandatory either way.
7. One user installation is the initial deployment unit. Organization tenancy, concurrent users and remote administration need product decisions before claiming support.

## Runtime/process boundaries

- Desktop frontend ↔ local API: authenticated local channel with origin/CSRF protections and per-install credentials. Do not expose a permissive unauthenticated localhost server.
- Tauri ↔ OS: explicit command allowlist and permission prompts; no arbitrary shell bridge.
- Backend ↔ Ollama: configured local endpoint, bounded requests, runtime/model capability checks. Never assume a model name or feature from a tag.
- Backend ↔ PostgreSQL: migrations, least-privileged application DB role; database name `cyber-ai` as required.
- Backend ↔ filesystem: configured data root, path-safe APIs and separate managed artifact area. User-selected paths require scoped grants.
- Sandbox: separate constrained worker boundary to be selected and threat-tested; do not execute untrusted code in the API process.

## Technology compatibility findings (verified 2026-11-30)

- Tauri 2 supports framework-agnostic frontend assets and documents Vite as recommended for React SPA; it requires Rust and OS-specific dependencies. Windows uses WebView2. This validates the proposed shell + React/TS direction, subject to build matrix testing. [Tauri frontend configuration](https://v2.tauri.app/start/frontend/) · [Tauri prerequisites](https://v2.tauri.app/start/prerequisites/)
- React documents TypeScript integration via JSX and React type packages; no conflict with a Vite SPA is identified. Pin matching current versions at implementation time and build in CI. [React TypeScript guide](https://react.dev/learn/typescript)
- FastAPI is compatible as the HTTP framework direction, but its own docs warn versions below 1.0 can have breaking minor releases and recommend pinning a tested range. Do not select a version until Python/OS/runtime dependencies are tested. [FastAPI versioning](https://fastapi.tiangolo.com/deployment/versions/)
- Ollama officially documents local API at `localhost:11434`, chat streaming, local model list/manage endpoints, vision images and embeddings. Its API is not strictly versioned; adapter contract tests and runtime version/capability reporting are required. Cloud endpoints must remain opt-in. [API](https://github.com/ollama/ollama/blob/main/docs/api/introduction.mdx) · [Vision](https://github.com/ollama/ollama/blob/main/docs/capabilities/vision.mdx) · [Embeddings](https://github.com/ollama/ollama/blob/main/docs/capabilities/embeddings.mdx)
- pgvector documents PostgreSQL 13+ support and release artifacts for current PostgreSQL majors; packaging differs by OS. PostgreSQL gives major releases yearly and five-year support windows. A target major must be selected with installer/extension/upgrade testing; do not infer universal Windows packaging compatibility from Docker/Linux artifacts. [pgvector](https://github.com/pgvector/pgvector) · [PostgreSQL version policy](https://www.postgresql.org/support/versioning/)
- PyTorch installation is platform and accelerator dependent; current selector documents CPU/CUDA/ROCm variants and a Python baseline that changes by release. Keep it optional and isolated from the core backend dependency set. [PyTorch install selector](https://pytorch.org/get-started/locally/)

Verification is documentation-level only. No versions were pinned and no compatibility build was run. Tool chains, Ollama, PostgreSQL/pgvector, Tauri bundling, Python wheels and GPU matrix need a Phase 1 spike.

## Proposed repository structure

```text
CipherNode-V4/
├── apps/desktop/                 # Tauri shell and narrowly scoped OS bridge
├── apps/frontend/                # React + TypeScript SPA
├── backend/                      # FastAPI composition root, API, auth, config
├── core/                          # domain/application modules (conversations, models,
│                                  # orchestration, memory, retrieval, multimodal, resources)
├── agents/                        # role policies/contracts; no agent-specific runtime duplication
├── modes/                         # CipherDuet, Handshake, supervised/autonomous policies
├── execution/                     # vault, sandbox, desktop pilot, permissions, artifacts
├── knowledge/                     # ingestion, document intelligence, embeddings, retrieval
├── studios/                       # image, audio, visual workflows
├── academy/                       # lesson/exercise/evaluation/progress domains
├── infrastructure/                # DB, storage, runtime, hardware, monitoring, backup adapters
├── security/                      # audit, secrets, policy, threat models
├── tests/                          # unit, integration, security, performance, end-to-end
├── docs/{requirements,architecture,decisions,testing,api}/
├── scripts/                        # reproducible developer/release utilities
├── docker/                         # optional reproducible DB/dev and isolated worker images
├── AGENTS.md
├── README.md
└── .gitignore
```

This is a logical map, not an instruction to create empty directories. Introduce a module only with its first defined contract and vertical slice. Keep package count and deployment topology small; split processes only for isolation, independent lifecycle or resource control.
