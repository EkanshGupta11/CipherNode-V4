# CipherNode V4 — Repository Instructions for AI Coding Agents

## 1. Product mission

Build CipherNode V4 as a reliable, local-first and offline-first AI workspace/appliance. This is a complete product, not a chatbot demo or a collection of disconnected mock screens. Preserve the approved product scope in `docs/requirements/requirements-matrix.md`.

The product scope includes:

- Workspace conversations, persistent threads, streaming, local model discovery/configuration and multimodal chat.
- Local-first provider/runtime management, initially through a capability-aware Ollama adapter.
- Router, Architect, Coder, Critic, Visualizer and Arbiter roles; multi-agent planning, orchestration, checkpoints, resumability and bounded autonomous execution.
- CipherDuet, Handshake and supervised/autonomous interaction modes.
- Execution Vault: isolated Python execution, bounded Coder-Critic-Sandbox correction loops, resource controls, artifacts and optional GPU/scientific capability packs.
- Desktop Pilot: permissioned screen understanding and desktop/app interaction with visible approval, cancellation and audit.
- User-controlled persistent memory, local document ingestion, research PDF parsing, embeddings, semantic retrieval and cited RAG.
- Image Studio, Audio Studio, Visual Engine and voice workflows using real, explicitly selected engines.
- Academy lessons, exercises, evaluations and progress.
- PostgreSQL + pgvector using database name `cyber-ai`, JWT-based authentication, Admin/Researcher/Analyst roles, RBAC, audit, local storage, hardware/resource monitoring and backup/recovery.
- Local file management and document intelligence. The V2 file-OS experience remains explicitly future scope.
- No mandatory external AI APIs, no external customer-data logging, no external training on customer data, and no unsupported claim of air-gapped compatibility.

Do not silently remove, replace, or mark a requirement complete. Every implementation task must identify the requirement IDs it affects. Deferrals and scope changes require an ADR explaining the reason, impact and owner decision.

## 2. Source of truth and document precedence

Before changing code, inspect the relevant project documents and current Git state.

- `docs/requirements/requirements-matrix.md` is the feature-scope and requirement-ID source of truth.
- `docs/architecture/system-architecture.md` defines the proposed system shape and architectural rules.
- `docs/architecture/module-boundaries.md` defines subsystem ownership and interfaces.
- `docs/architecture/data-flow.md` defines proposed request, job and data flows.
- `docs/architecture/security-architecture.md` defines the security baseline and required evidence.
- `docs/architecture/offline-architecture.md` defines offline and air-gap constraints.
- `docs/architecture/deployment-architecture.md` defines proposed deployment profiles.
- `docs/decisions/architecture-decisions.md` records accepted directions and unresolved decisions. A decision marked proposed or unresolved is not final approval.
- `docs/testing/acceptance-criteria.md` defines prospective acceptance evidence. A criterion is not passed until actual test/build evidence exists.

If documents conflict, do not silently choose one. Report the conflict and propose a resolution. Record accepted changes in an ADR and update the affected source documents consistently.

## 3. Architectural constraints

The current proposed architecture is a modular monolith:

- Desktop shell: Tauri 2.
- Frontend: React + TypeScript, built as a Vite SPA.
- Backend: one Python/FastAPI application process with clearly bounded modules and application use cases.
- Persistence: PostgreSQL + pgvector, database `cyber-ai`; do not replace this with SQLite or a file-based mock database.
- Local inference: provider interface with Ollama as the initial local adapter. Discover model IDs and capabilities at runtime; do not assume universal model names or features.
- Storage: local artifact/data root with scoped access and checksums.
- Long-running or untrusted work: durable jobs and separate constrained workers where required. Do not run untrusted code inside the API process.

Keep the product a modular monolith unless an ADR proves a separate process is required for isolation, lifecycle or resource control. Do not create a fleet of microservices.

Do not create the entire proposed folder tree as empty scaffolding. Add a module when its first real contract and vertical slice are implemented.

Do not introduce a technology, framework, service, cloud dependency or database replacement just because it is familiar. Validate compatibility against the actual target OS, Python/runtime versions and packaging constraints. Pin versions only after a working compatibility test and record the tested matrix.

Heavy scientific/GPU libraries are optional capability packs or isolated worker environments. They must not become mandatory imports for the core backend or prevent the base app from starting on a machine without the relevant GPU stack.

## 4. Privacy and security are product requirements

- Default to local inference and local storage. External providers/adapters must be disabled until explicitly configured and approved by policy.
- Do not add telemetry, analytics, crash reporting, remote logging, external training, or phone-home behavior without explicit product approval.
- Never place credentials, private keys, tokens, customer prompts, file contents or secrets in source control, frontend bundles, prompts, logs or test fixtures.
- Treat model output, retrieved documents, uploaded files and tool output as untrusted input.
- Apply default-deny authorization. Enforce resource ownership and scope, not merely UI role visibility.
- The local API is not trusted merely because it uses localhost. Apply per-install authentication/session controls, origin/CSRF protections, narrow binding and input validation.
- Never expose the Ollama management endpoint to a remote network by default.
- Execution and desktop-control actions require narrow capabilities, budgets, audit events, cancellation and user-visible approvals where specified.
- Sandbox network access and host filesystem access are denied by default. Do not claim sandbox isolation until escape/resource-limit tests pass on each supported OS.
- Do not claim air-gap support until the complete packaged dependency set passes the network-disabled installation and acceptance procedure in the offline architecture document.
- No security certification, compliance claim or production-readiness claim without evidence.

## 5. Engineering and anti-hardcoding rules

- No hardcoded model IDs, provider endpoints, API keys, ports, machine-specific paths, GPU availability, resource capacities, secrets, role permissions or environment assumptions.
- Put environment-specific values in validated configuration with safe defaults and explicit diagnostics.
- Use capability discovery and typed contracts. If a capability is missing, return a precise unavailable/unsupported state; never fake a successful result.
- Use real integrations for acceptance evidence. Mocks are allowed for isolated unit tests, but may not be presented as proof of a working database, model, parser, sandbox, media engine or desktop integration.
- Persist jobs, state transitions and checkpoints that must survive process restart. Do not rely on in-memory queues as the source of truth.
- Use migrations for database changes. Include rollback/recovery considerations for destructive or data-shape changes.
- Validate uploads, content types, size limits, paths, timeouts, cancellation and resource budgets.
- Keep errors actionable and redact secrets and customer content.
- Do not add speculative abstractions or premature plugins. Prefer small, testable interfaces with explicit ownership.

## 6. Required working method for every task

1. Inspect the current branch, working tree, relevant source documents, existing implementation and test commands before editing.
2. State the task's scope, affected requirement IDs, intended files/modules, dependencies and acceptance criteria. For an explicitly authorized, well-scoped task, do not stop for approval on routine implementation details.
3. Identify genuinely blocking product/security decisions. Do not invent answers. Recommend a default and explain trade-offs; ask the product owner only when the choice materially affects privacy, safety, compatibility, cost or user experience.
4. Implement one complete vertical slice at a time. A slice should include the necessary UI/API/domain/persistence/adapter pieces and tests, not just placeholder screens or empty modules.
5. Add or update tests with the implementation. Run the narrowest relevant tests first, then the full applicable suite.
6. Run formatting, linting, type checks, build and integration/security tests that apply. Do not report a check as passed unless it was actually run and passed.
7. Inspect the final diff for unrelated changes, hardcoded values, secrets, missing tests and accidental scope reduction.
8. Update the relevant requirement traceability, API/architecture docs and ADRs when behavior or decisions change.
9. Finish with a factual report: changed files, requirement IDs addressed, commands run, pass/fail results, known gaps, risks and next task.

Do not ask the product owner to manually write application code. Prefer commands that can be copied and run, and explain any action that genuinely requires human interaction (for example, OS permissions, account sign-in, hardware testing or product approval).

## 7. Git and collaboration rules

- Work on a dedicated feature branch for each implementation slice. Never make implementation changes directly on `main`.
- Keep changes focused; do not mix unrelated features in one branch.
- Do not force-push, rewrite shared history, delete branches, change repository visibility, modify secrets or alter GitHub settings without explicit authorization.
- Do not merge a pull request or push directly to `main`.
- A task may explicitly authorize pushing its feature branch and opening a pull request after local checks pass. Otherwise keep changes local and report the exact Git commands needed.
- Never discard uncommitted user changes. Inspect `git status` and diffs before any cleanup or reset.
- Do not commit generated model weights, databases, local artifacts, virtual environments, build outputs, secrets or private user data.

## 8. Test and evidence expectations

- Unit tests for domain rules, validation, state transitions, authorization decisions and budgets.
- Contract tests for API, events, model/provider adapters and agent input/output schemas.
- Integration tests against real PostgreSQL + pgvector and real selected runtime versions when claiming those integrations work.
- Security tests for authorization, scope isolation, path traversal, hostile documents, prompt injection/tool policy, sandbox boundaries, token handling and egress.
- End-to-end tests for complete UI-to-backend workflows on declared OS/hardware profiles.
- Release evidence for clean installation, migrations, backup/restore, dependency/license inventory and offline behavior.

Tests must distinguish fixtures from real integration evidence. Record the tested OS, CPU/GPU, runtime, model and dependency versions where relevant. Untested combinations remain unverified.

## 9. Performance and product quality

- Optimize for a responsive, dependable local desktop product, not a high-complexity architecture diagram.
- Make large model/media/scientific capabilities optional and resource-aware.
- Handle missing runtimes, missing models, insufficient disk/RAM/VRAM, interrupted downloads, cancellation, process restart and database unavailability explicitly.
- Avoid unnecessary background processes and mandatory Docker requirements for consumer installs unless an approved deployment decision requires them.
- A visually complete screen is not a completed feature. Every control must have real behavior, loading/error/empty states and relevant tests.

## 10. Scope discipline

The V2 file-OS experience is future scope; do not implement it as part of V4 without a separate approved plan. Other broad requirements may be staged, but none may disappear from the traceability matrix. Implementation order is governed by dependencies and approved phase plans, not by whichever feature is easiest to demo.
