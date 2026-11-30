# Data flow and data placement

Proposed architecture only. Central CipherDB is authoritative for tenant/platform records. Device Node keeps local assets and acts only under paired, scoped capabilities. Offline synchronization and conflict resolution are unresolved; no automatic multi-writer merge is implied.

## Browser login and tenant context

Browser authenticates to central platform → identity resolves user/session → user selects organization/workspace from current memberships → platform authorizes every object/action and stamps verified tenant/workspace context on internal operations → CipherDB enforces typed scoped operations. Tenant IDs in browser requests are selectors, never authority. Invitation acceptance creates a membership only after authenticated, expiring, single-use invite validation.

## Device registration and outbound pairing

Device Node generates/obtains device identity → user starts pairing in authenticated browser/platform → short-lived one-time pairing transaction binds device to user/org and requires local confirmation → platform records device and capability grants → node opens authenticated outbound channel → platform sends scoped capability requests only over that channel. Revocation kills sessions and grants. No inbound listener is opened for remote control. Pairing method, key custody and recovery are open decisions.

## Browser-to-local-AI workflow

Browser submits tenant/workspace thread and prompt → central API authenticates and authorizes conversation → platform records durable user message and generation state in CipherDB → router chooses an authorized online paired node with requested model capability → typed command sent over node's authenticated outbound channel → node validates current identity/grant/user-local policy and discovers/uses actual Ollama model → streamed deltas travel node → platform, are associated with run/tenant/device and streamed to browser → final state persists in CipherDB. Cancellation/revocation/node loss stops or marks interrupted; reconnect/replay is idempotency-checked. Platform does not receive arbitrary device paths or shell commands.

## Central versus device data

**Central CipherDB/platform:** orgs, users, memberships, roles, invites, device registry/revocation, workspaces, conversations explicitly intended for cross-browser continuity, run/job state, approvals, audit, file metadata, memory/knowledge metadata and later vector records, studio/Academy records, backup manifests. Tenant scopes and retention apply.

**Device-local:** model weights and installed model inventory, Ollama/runtime details, device hardware facts, local file bytes and scoped opaque file handles, temporary input/output, local artifacts unless user uploads, local execution environment, device permission state and pending audit events. Browser or central platform never silently syncs these. Explicit upload/sync must name destination, tenant, scope, retention and size.

## Offline and conflict behavior

Unresolved: whether a browser can use central app offline; whether a Device Node may queue operations; which objects may be created offline; conflict policy for simultaneous edits; merge semantics for threads, files, memory and audit; revocation behavior during disconnection; retention of queued prompts/artifacts; whether node-local cache is encrypted; and how stale membership is bounded. Safe provisional posture: local inference can continue only for already authorized local actions under unexpired grant; central persistence/tenant-shared writes require online authorization until a sync/conflict ADR is approved. This is a recommendation, not an accepted product decision.

## Documents, retrieval and media

Upload or explicitly granted local file reference → tenant/ownership checks → bounded parser worker → source blob placement chosen by policy → text/page offsets and chunks → local embedding adapter → CipherDB vector roadmap/index version. Query checks tenant ACL before ranking and returns citations. Device-local source remains local unless uploaded. Media jobs use typed engine capability/consent, bounded artifact result and provenance. Agent actions pass through orchestration and scoped capability broker.

## Recovery and audit

CipherDB snapshot + durable journal boundary + manifests are backed up consistently. Device pending audit events sync with stable IDs and authenticated device identity, subject to retention/conflict decision. Audit records metadata by default, not prompt/file body. Restore must verify checksums and tenant/reference integrity.
