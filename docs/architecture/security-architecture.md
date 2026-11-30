# Security architecture

Status: design baseline, not a security certification. Threat model and OS-specific controls require review before implementation of execution or desktop automation.

## Assets and threats

Assets: prompts, conversations, files, derived embeddings, memory, credentials, model configuration, execution artifacts, audit history and desktop control. Threats include malicious documents/model output, prompt injection, cross-user data access, local web origin abuse, compromised dependency/runtime, sandbox escape, path traversal, token theft, unauthorized desktop action, resource exhaustion, backup theft and accidental network egress.

## Trust boundaries

1. React WebView is untrusted input; validate every API and Tauri command.
2. Loopback API is not inherently private. Bind narrowly; pair with per-install secret/session, strict origin/CSRF checks and rate limits. Never put long-lived credentials in frontend storage.
3. Backend application is trusted for policy but treats models, files, retrieved text and tool output as untrusted.
4. Ollama/model runtime is a separate local process and may have broad local access; configure loopback only and document its trust implications. Do not expose its management API to remote networks.
5. Sandbox worker is hostile-code boundary; deny network and host mounts by default, drop privileges, cap CPU/memory/process count/time/disk, isolate temp storage, and destroy after job. Validate actual platform primitive against escape tests; no claim before evidence.
6. Desktop adapter crosses into user session; require user-visible session, scoped action grants, immediate stop, and sensitive-action approvals.
7. Database/artifact/backup stores are local protected data; use OS permissions and encryption-at-rest strategy selected per deployment.

## Identity and authorization

JWT is required by product, but local desktop bootstrap/session design is unresolved. Define issuer, audience, short access-token lifetime, refresh rotation/reuse detection, signing-key storage/rotation, revocation and logout before implementation. Roles Admin, Researcher and Analyst are coarse bundles only; every operation also checks resource ownership, workspace scope and action permission. Default deny. Admin does not bypass explicit execution safety boundaries. Approval is bound to principal, exact action/resource, scope, expiry and one-time nonce; any material plan change requires a new approval.

## Data handling and privacy

- Data classification, retention, deletion/export and organization tenancy remain to be decided. Minimize content in logs and telemetry; default logs include event IDs, timing, provider status and error codes, not prompts/files.
- No mandatory cloud AI or remote telemetry. Optional external integrations require explicit endpoint/credential setup, per-request disclosure and egress allowlist. External training is prohibited.
- Secrets are loaded from OS credential store or protected configuration; never stored in repo, prompt, artifact, crash report or frontend bundle.
- Encryption at rest and backup encryption must be specified per OS and deployment; PostgreSQL/pgvector do not themselves establish this guarantee.
- Audit records identify actor, action, target reference, authorization decision, approval, timestamp, outcome and correlation ID. Protect from ordinary application update/delete; retention and tamper-evidence strategy are open decisions.

## API and dependency controls

Schema validation, size limits, content-type allowlists, timeouts, cancellation, per-principal quotas, secure headers and structured error redaction. Pin and inventory dependencies; verify signatures/hashes and licenses for offline bundles; separate optional heavyweight extras. Model downloads are explicit operations and disclose size/source/license. Reject unrecognized capabilities rather than guessing.

## Required security evidence before claims

Threat-model review; auth/RBAC tests; cross-scope isolation tests; fuzzing/validation of file inputs; path traversal tests; prompt injection tests with tool policy; sandbox boundary and resource-limit tests on each target OS; API origin/CSRF tests; dependency/SBOM and offline egress inspection; backup confidentiality/restore tests; desktop approval/cancel/audit tests. No evidence exists yet.
