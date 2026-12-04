# Module boundaries and interfaces

All contracts below are proposed. CipherDB, platform and Device Node are not implemented. The central host is intended to run headlessly. HTTP/event schemas and the internal CipherDB client contract must be versioned before product code; see `cipherdb-client-boundary.md`.

| Boundary | Owns | Contract | Prohibited coupling |
|---|---|---|---|
| Browser web client | Views, user input, ephemeral UI state | Versioned platform commands/queries/events; browser session | No direct CipherDB or Ollama access; no authorization based on hidden UI controls. |
| Platform API/composition | Request validation, identity middleware, routing, lifecycle | Typed public API, stream/event contract, request IDs | No domain policy in route handlers or direct storage-file manipulation. |
| Identity/org/workspace | Users, organizations, memberships, invitations, roles, sessions | Login/invite/accept/member/device registration APIs; identity events | Client-supplied tenant context is not authoritative. |
| Authorization/policy | Role and resource policy, capability issuance, approval | `authorize(principal, tenant, workspace, action, resource)` | No trust from role label alone or from node possession alone. |
| Device registry/pairing | Node identity, pairing, revocation, capabilities, sessions | Pair/approve/revoke; outbound session; `NodeCapabilityRequest/Result` | No inbound arbitrary shell/file-control listener. |
| Device Node | Local Ollama discovery, file handles, hardware, later OS/execution adapters | Outbound authenticated connection; typed capabilities; local consent | No broad remote filesystem or shell API; no central direct device access. |
| Conversations | Tenant/workspace threads, messages, generation refs | CRUD/append/stream state; `MessageCommitted` | No provider SDK or direct CipherDB file access. |
| Model/router | Runtime/provider configs, discovered model facts, node selection | discover/capabilities/generate/cancel | Never hardcode model IDs; route only to authorized, paired device. |
| Orchestration/agents/modes | Plans, runs, typed role contracts, checkpoints, mode transitions | Versioned `AgentRequest`, result/failure/handoff, durable run events | Agent outputs are proposals, not authorization; no direct DB writes or unbrokered side effects. |
| CipherDB | Typed catalog, transactions, journal, indexes, recovery, tenant enforcement | One owner instance in the central host; typed bounded server-only client and diagnostics | No SQL/third-party database fallback; one process owns its directory; browser/node clients cannot connect directly. |
| Knowledge/files/memory | Tenant metadata, ingestion, source spans, chunks, index versions, memory | Scoped upload/file capabilities; retrieval with citations | No unscoped local paths; no implicit sync. Vector storage belongs in CipherDB roadmap. |
| Execution/Desktop Pilot | Brokered jobs and platform-specific Device Node actions | Scoped capability, approval, limits, cancellation, artifacts | Never run untrusted code in central API; no arbitrary device shell. |
| Studios/Academy | Media jobs/artifacts; lessons/exercises/progress | Typed jobs and tenant-scoped records | No fake outputs or hidden model downloads. |
| Audit/backup/resource policy | Security event envelope, backup manifests, metrics/resource leases | Append/query/export under policy; snapshot/restore reports | No prompt/file content by default; no telemetry egress. |

## Device protocol envelope (proposed)

Each command/event includes protocol version, message ID, correlation/run ID, device ID, authenticated principal ID, tenant and workspace scope, capability name, resource handle (not arbitrary host path), requested operation, bounded arguments, issued/expiry times, nonce/idempotency key, deadline and cancellation token. The platform derives principal and membership; the node verifies the paired device identity and local grant. Sensitive capabilities require user-visible consent. Responses include typed status, bounded output/artifact references, capability/runtime metadata and safe diagnostics. No secrets or unrestricted command strings are permitted.

Node opens outbound authenticated session and receives only messages addressed to its device identity. Pairing requires user-visible local confirmation or an equally strong approved enrollment method; revocation invalidates sessions and outstanding grants. Reconnect does not replay effectful commands without idempotency validation. Device-specific audit records are queued locally if disconnected; sync semantics/retention remain unresolved.

## CipherDB boundary

See `cipherdb-specification.md` and `cipherdb-client-boundary.md`. Modules use typed repositories/transactions, not peer module writes or storage internals. Tenant context is minted by trusted server authorization and bound to the transaction/session. DB API has explicit conflict, deadline/cancellation, durability and error semantics. Cross-module operations use one transaction only when boundary ownership permits; otherwise use idempotency and outbox/inbox patterns. No SQL compatibility is implied. Browser and Device Node clients call only the central application API.

## Agent contracts

Agent request includes tenant/workspace/principal, run/step/role, mode, correlation, deadline, budget, policy context and references to authorized context. Results are structured content/evidence refs/proposed actions/usage; failure returns stable code and safe diagnostic; handoff names recipient and requested capability. Orchestrator validates schema and policy. Only a broker can enact side effects. Model output, retrieved data and node outputs are untrusted.

## Events and dependencies

Events are versioned facts delivered at least once; consumers deduplicate IDs; no exactly-once side-effect promise. Persist state/outbox atomically where required. Keep bounded synchronous requests and durable jobs for media, ingestion, orchestration and execution. Avoid circular module dependencies. Shared kernel limited to identity/scope, resource/artifact references, event envelope and error taxonomy.
