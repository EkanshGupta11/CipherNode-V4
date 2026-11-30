# Data flow

Status: proposed flows, not implemented. All durable records and artifacts are local by default. Network egress is denied unless a configured optional adapter is invoked under policy.

## Chat and streaming

1. UI submits a user message with thread ID and idempotency key.
2. API authenticates the local client, validates input/attachments and authorizes thread access.
3. Conversation use case commits the message and a generation job/request record.
4. Model adapter verifies runtime availability and model capabilities, then sends request to configured Ollama/local runtime.
5. Provider chunks are normalized to internal events (`started`, `delta`, `usage`, `completed`, `failed`, `cancelled`). API streams events to UI; reconnect uses run/event cursor if supported by chosen transport.
6. Final assistant message and usage/runtime metadata commit durably. Cancellation propagates to provider where supported; terminal state is reconciled after disconnect.

Prompts and outputs stay local unless user explicitly configures an external provider. Audit stores action metadata and identifiers, not prompt contents by default.

## Document ingestion and retrieval

Upload or user-granted file reference → size/type/quarantine checks → immutable source blob → parser job in constrained worker → text plus page/region offsets → chunk records with source hash/parser version → locally selected embedding adapter → vector rows tagged with model ID/revision/dimension → indexed status. Query embeds with matching index configuration, filters by principal/workspace and ACL before nearest-neighbor ranking, then returns chunks with source references. Generation receives only authorized excerpts and returns citations linking to source/page. Parser/embedding failure leaves source and job state inspectable; reindexing creates a new index version before activation.

## Agent/orchestration

User goal → mode and policy resolution → planner emits typed plan → orchestrator validates dependency graph, budgets and required approvals → role invocation(s) → validated structured results → broker-mediated tool actions → checkpoint and audit events → Arbiter/user-facing synthesis. Each step records inputs by reference, output digest, role/provider metadata, policy decision and checkpoint. Secrets and unrelated conversation context are excluded.

## Execution Vault and Desktop Pilot

Request → authorization and explicit capability grant → immutable execution/action specification → isolated worker or OS adapter → live status/cancel signal → bounded output/artifacts → result, resource usage and audit. Desktop actions require a visible user-approved session and narrow app/window/action scope; sensitive actions pause for approval. Execution code cannot access backend credentials, database socket or arbitrary host paths. Exact isolation primitive is unresolved pending target OS and threat tests.

## Media and voice

Typed workflow job links inputs, engine capability, consent/permission, limits and output artifact. Audio capture goes through OS permission; transcription, synthesis and image operations use selected local engines by default. Outputs are stored as artifacts with checksums, derivation links and retention. Unsupported model/codec/accelerator returns capability error instead of synthetic result.

## Backup and recovery

Snapshot DB plus object manifest and blobs at a consistent boundary; encrypt backup using user/organization-managed key policy; verify checksums and restore into isolated target. Recovery must preserve cross-references and audit sequence. Key recovery and RPO/RTO are product decisions. Backups contain customer data and never leave local boundary absent explicit destination configuration.
