# Proposed first real end-to-end vertical slice

Status: proposal; requires product-owner approvals and compatibility evidence. No implementation or tests have been run.

## Goal

Prove that CipherNode can run as a local desktop workspace, persist a conversation in the required real PostgreSQL database `cyber-ai` with pgvector enabled, discover a locally installed Ollama model without a hardcoded model identifier, and stream a real model response to the UI. This is the smallest slice that exercises the proposed Tauri/React client, Python/FastAPI modular monolith, real DB and real local inference boundary together.

## Included requirements

- W-01: create/list/open a thread, append user/assistant messages, survive backend/app restart.
- W-02: actual incremental stream, cancel, terminal status and explicit disconnect failure behavior.
- W-03: connect to configured Ollama, discover current installed models, select a discovered model, surface runtime/capability errors. Model ID is read from discovery/config at runtime.
- I-01: connect to real PostgreSQL + pgvector with database exactly `cyber-ai`; migrations and extension presence checked.
- I-02 minimum: product-owner-approved local bootstrap and authenticated local API; protect thread ownership. Full role matrix/JWT lifecycle remains P9 unless slice approval brings it forward.
- I-03 minimum: local storage/config boundary and content-minimizing audit events for sign-in, thread access and generation outcome.
- P-01: no external AI provider or telemetry; verify network egress behavior for the slice.

Explicitly excluded: agents/modes, memory/RAG, file upload, vision/voice/image editing, arbitrary tools/code, desktop control, Academy, GPU packs, multi-user/server tenancy, cloud providers, production installer and air-gap compatibility. These are staged, not removed.

## Architecture path

Tauri 2 shell hosts a React/TypeScript SPA → authenticated loopback FastAPI route → application use case → conversation domain and model-provider port → PostgreSQL adapter (messages/thread plus durable generation state) and Ollama adapter. Backend normalizes stream chunks into a versioned internal event contract and persists final assistant content. A cancellation command addresses the generation ID. Local config provides endpoint/data root; validate values and bind narrowly. Keep API/domain modules bounded. Do not add a queue/worker service for this slice unless runtime testing shows a lifecycle need; generation can be request-scoped with persisted state and cancellation, while later durable agent/media jobs need jobs/checkpoints.

pgvector is initialized and version-checked to prove the required persistence dependency; no embedding/retrieval feature is implied by installing the extension.

## Failure cases the slice must handle

- PostgreSQL unavailable, wrong database name, migration failure, pgvector missing or unsupported extension: startup/degraded state is actionable; no fallback DB.
- Ollama unavailable, malformed endpoint, no installed models, model removed after discovery, unsupported selected capability, generation error or stream interruption: visible precise error; never fabricate a response.
- User cancels or closes app during generation: cancellation is propagated where supported, durable generation state reconciled on restart, no duplicate final message.
- Expired/invalid auth, cross-thread access, hostile Origin/CSRF request, oversized input and invalid config: deny safely and audit without prompt content.
- Disk full/write failure and backend restart: preserve committed user message and mark generation interrupted/failed; thread remains usable.
- Network access attempt by the app when no external integration is configured: blocked/absent; egress evidence captured.

## Verification evidence required (all currently NOT RUN)

1. Compatibility spike report records OS, CPU/RAM, exact tested Tauri/Rust/Node/React/FastAPI/Python/PostgreSQL/pgvector/Ollama versions; versions are selected only after successful spike.
2. Real integration: create `cyber-ai`, enable/query pgvector, apply fresh migrations, CRUD thread/messages, restart and verify persisted ordering.
3. Real Ollama: query runtime model list, choose a discovered model, perform actual streamed chat, cancel a second generation, and verify behavior with runtime stopped/model unavailable. Record model ID/revision, but do not bake it into generic product logic.
4. UI-to-backend end-to-end on approved target OS: desktop shell launches; user authenticates; thread round-trip; stream visibly incremental; restart preserves state.
5. Security: auth/session, origin/CSRF, object ownership, invalid payload/limits, secret/content redaction, loopback binding and no external provider default.
6. Failure/recovery: DB down/migration error, runtime down, interrupted stream, app restart, disk write error. Evidence should show explicit state and no fabricated success.
7. `git diff --check` is a documentation-task check only; no application tests/builds run during Phase 0.5.

## Gate and limitations

Gate requires passing evidence for all seven items on the approved target configuration and documented known gaps. Passing it proves only this slice. It does not prove cross-platform support, role-based organization access, production packaging, long-running job resilience, model quality, full offline operation or air-gap support. Air-gap claims remain prohibited until P-02 full dependency closure/network-disabled acceptance passes.
