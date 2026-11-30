# Architecture decisions and open decisions

Decision log is proposed unless explicitly marked. Date: 2026-11-30.

## Accepted direction

### ADR-001: Modular monolith

**Decision:** one Python/FastAPI application process with strongly bounded domain modules and adapter ports. Tauri/React is a desktop client; PostgreSQL and Ollama are infrastructure processes. **Reason:** fits local-first appliance deployment while keeping operations and data consistency simpler than microservices. **Trade-off:** long-running GPU/media/execution work still needs isolated workers; worker is a security/resource boundary, not a new business microservice. **Status:** proposed by product owner; refine during implementation.

### ADR-002: Local-first provider boundary

**Decision:** all inference goes through a capability-aware provider interface; local Ollama is the initial adapter. No model ID is hardcoded as universal. Cloud adapters are optional, explicitly configured and policy-controlled. **Trade-off:** provider feature parity is not assumed; API and model capabilities need negotiation and tests.

### ADR-003: PostgreSQL + pgvector

**Decision:** relational source of truth and vector extension in database named `cyber-ai`. **Trade-off:** extension packaging/upgrade burden across desktop OSes; deployment spike required. pgvector supports PostgreSQL 13+, but exact selected major/extension binary matrix remains open.

### ADR-004: Desktop boundary via Tauri 2 + React/TypeScript

**Decision:** Tauri shell with static React SPA (Vite is documented recommended path). OS access is mediated by narrow commands. **Trade-off:** Rust toolchain/WebView behavior and OS permissions add platform-specific validation.

### ADR-005: Heavy scientific stack optional

**Decision:** PyTorch and GPU/scientific extras are capability packs or isolated worker environments, not mandatory API dependencies. **Reason:** hardware and wheel compatibility varies; keep base install lighter. **Trade-off:** users without pack do not receive those capabilities and UI must represent that honestly.

## Proposed repository structure

```text
CipherNode-V4/
├── apps/{desktop,frontend}/
├── backend/{api,application,authentication,authorization,configuration,events}/
├── core/{intelligence,orchestration,conversations,models,memory,retrieval,multimodal,reasoning,resource_manager}/
├── agents/{router,architect,coder,critic,visualizer,arbiter}/
├── modes/{cipherduet,handshake,autonomous}/
├── execution/{vault,python_runtime,sandbox,desktop_pilot,permissions,artifacts}/
├── knowledge/{document_intelligence,ingestion,embeddings,vector_search,research_rag}/
├── studios/{image_studio,audio_studio,visual_engine}/
├── academy/{lessons,exercises,evaluations,progress}/
├── infrastructure/{database,storage,model_runtime,hardware,monitoring,backup}/
├── security/{audit,secrets,policies,threat_models}/
├── tests/{unit,integration,security,performance,e2e}/
├── docs/{architecture,requirements,decisions,api,testing}/
├── scripts/  docker/  AGENTS.md  README.md  .gitignore
```

Logical only. Folders appear alongside first contract/vertical slice; no empty scaffolding is required.

## Unresolved decisions (must be answered or explicitly deferred)

1. Initial target OSes/architectures, supported OS lifecycle, and minimum CPU/RAM/disk/GPU tiers?
2. Single-user desktop only for V1, or organization/server and multi-user tenancy in initial release?
3. Is PostgreSQL mandatory in consumer install, embedded/managed as a service, or externally administered? Which exact supported OS packaging path for pgvector?
4. JWT issuer/bootstrap for local desktop: local account/password, OS identity, organization IdP, or combinations? Password recovery and signing-key custody?
5. Data encryption-at-rest/key recovery, retention/deletion, export, and tenant/workspace boundaries?
6. Which named, licensed model assets are supported initially for chat, vision, embeddings, speech and image editing? User-managed downloads or curated bundles? Minimum context/quality expectations?
7. Which local speech recognition/synthesis and image-editing engines are intended? Hardware, codec, license and offline requirements?
8. Sandbox mechanism per OS (container, restricted process, VM, other), network policy, allowed packages, persistence and threat level? Arbitrary Python package installation allowed?
9. Desktop Pilot supported OS/apps and actions; how are user-visible approvals and sensitive operations defined?
10. Meaning of CipherDuet and Handshake user experience/transition rules; what distinguishes supervised from autonomous limits?
11. Agent identity, role prompt ownership, model selection, deterministic vs model-generated plans, maximum parallelism/time/token/cost budgets?
12. External integrations allowed, configuration UX and egress review policy?
13. Backup destination/key custody, retention, RPO/RTO and restore target?
14. Academy content ownership, evaluation rubric, progress portability and any education/privacy constraints?
15. V2 file OS scope and boundary with actual filesystem operations?

## Compatibility evidence status

Official documentation confirms the broad choices can interoperate at the interface level, but no exact versions or builds are approved. See compatibility findings in `system-architecture.md`. Phase 1 should produce a pinned lockfile/build matrix, minimal vertical proof and version compatibility ADR before implementation expands.
