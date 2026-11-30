# Module boundaries and interfaces

All modules are planned. The following contracts are language-neutral concepts; concrete schemas belong in `docs/api/` and code schemas when implementation is approved.

| Module | Owns | Public interface / events | Must not own |
|---|---|---|---|
| API/composition | HTTP auth middleware, request validation, routing, lifecycle | REST commands/queries; stream endpoint | Domain decisions or direct model calls |
| Identity & policy | Principals, roles, grants, approval decisions | `authorize(principal, action, resource, context)`; grant/revoke events | UI role logic; implicit trust of local caller |
| Conversations | Threads, messages, attachments references | create/list/get/append; `MessageCommitted` | Raw file bytes, provider SDKs |
| Model catalog/runtime | Provider configs, discovered model metadata, capabilities | discover/show/chat/cancel; capability and runtime status | Product agent roles or hardcoded model IDs |
| Orchestration | Runs, plans, steps, leases, checkpoints | create/advance/pause/resume/cancel; run events | Agent prompt logic, uncontrolled side effects |
| Agents | Role-specific policies and typed reasoning outputs | `AgentRequest` → `AgentResult`/`AgentFailure` | Direct DB writes, direct arbitrary tools |
| Modes | Interaction policy, handoff and approval requirements | transition/resolve mode; mode-change events | Duplicate orchestration scheduler |
| Execution broker/Vault | Tool registry, execution jobs, limits, approvals | submit/poll/cancel; artifact/result events | Running untrusted code in API process |
| Desktop Pilot | OS capture/input adapters and action plans | request session/action; action events | General-purpose shell execution |
| Files/knowledge | File metadata, ingestion jobs, source spans, chunks/index versions | upload/scan/ingest/query/delete; ingestion events | Model lifecycle or conversation ownership |
| Memory | User-approved memory records and provenance | retrieve/propose/accept/delete | Silent learning or implicit retention |
| Studios | Media jobs and workflow composition | create job, progress, output artifact | Hidden model downloads or unbounded work |
| Academy | Versioned lessons, exercises, rubrics and progress | course/exercise/evaluate | Production authorization decisions |
| Storage | Blob/artifact bytes and checksums | put/get/stream/delete with scoped reference | Business metadata or arbitrary path access |
| Audit | Append-only security/action event records | append/query/export under policy | Customer prompt/body capture by default |
| Resource manager | Hardware facts, quotas, active resource leases | capabilities/snapshot/reserve/release | Fabricated GPU availability |
| Backup | Snapshot manifests and restore orchestration | backup/verify/restore | Cryptographic key escrow without policy |

## Agent communication contract

Every invocation carries `run_id`, `step_id`, `agent_role`, `principal_id`, `mode`, `correlation_id`, `deadline`, `budget`, `policy_context`, and a versioned typed payload. Results are one of:

- `AgentResult`: structured content, references to evidence/artifacts, proposed next action(s), confidence/limitations where applicable, usage metadata.
- `AgentFailure`: stable error code, retryability, safe diagnostic, and provider/runtime metadata. Never include secret values.
- `AgentHandoff`: recipient role, purpose, minimal context references, requested capability, and whether approval is required.

An agent proposes; the orchestrator validates schema, policy, budget and state transition. Only execution broker tools perform side effects. Agent messages are not authorization. Context is reference-based and filtered by principal, retention and data classification. Persist checkpoints before externally visible effects; use idempotency keys for effectful steps. Tool outputs are untrusted input to subsequent agents.

## Dependency and event rules

- Synchronous calls for bounded queries/commands; durable jobs for ingestion, media generation, execution, backup and long orchestration.
- Events are versioned facts, delivered at least once; consumers deduplicate by event ID. Do not promise exactly-once side effects.
- Outbox/inbox or equivalent transaction pattern required when DB state and event publication must commit together.
- No circular module dependencies. Cross-cutting abstractions (principal, artifact reference, audit envelope, job ID) live in a small shared kernel with compatibility policy.

## Refined repository map

Use the user-proposed tree as the logical destination with these refinements: API/application code is composition, not a second domain; authentication and authorization share a principal contract but remain separate mechanisms; execution permissions are policy-owned and broker-enforced; vector search belongs to Knowledge while pgvector stays an infrastructure adapter; agent role modules contain contracts/policies, not duplicated schedulers; filesystem artifacts are separated from user-selected file grants. Do not create module directories until first implementation slice.
