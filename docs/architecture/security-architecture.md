# Security architecture

Status: proposed baseline, not a certification or tested design. Multi-tenancy and device trust are foundational. Threat model review and tests precede release claims.

## Assets and threats

Assets: tenant records, prompts, files, memory, embeddings, credentials, model/runtime state, device identity, approvals, execution/media artifacts, CipherDB journal/backups and audit. Threats: cross-tenant access, confused deputy, invitation abuse, stolen/replayed device identity, rogue node pairing, revoked node reconnection, browser CSRF/XSS, malicious model/document output, filesystem/shell escalation, sandbox escape, CipherDB corruption/replay, backup theft, resource exhaustion and unintended egress.

## Trust boundaries

1. Browser is an untrusted client. API validates every field and origin; UI visibility is not authorization.
2. Central platform is trusted to resolve memberships and policy but treats model, document, node and user content as untrusted.
3. Device Node is separately trusted only after cryptographic registration/pairing; it remains user-controlled and may be compromised. Give it no central-wide access.
4. Node-to-platform is outbound authenticated and device-bound. No arbitrary inbound remote-control port. Each request carries short-lived scoped capability, tenant/principal, resource handle, expiry, nonce, budget and cancellation. Revocation invalidates active channels/grants; exact mechanism requires spike.
5. Device-local Ollama, files and OS adapters are not remotely exposed. No arbitrary path/shell API. Local user consent guards file/desktop/execution capability.
6. CipherDB is trusted persistence boundary; browser/node cannot open DB protocol. Internal clients are least-privileged and tenant scope is mandatory. Corruption is detected, not silently ignored.
7. Isolated workers execute hostile parsing/code/media only after OS-specific boundary tests; no untrusted code in API process.

## Tenant identity and authorization

Organizations, users, workspaces, memberships, Admin/Researcher/Analyst roles, invitations and devices are core records. Authenticate user; derive tenant membership and workspace scope server-side for every request/job/event/artifact. Role is only a permission bundle; check resource owner, tenant, workspace, action and capability. Do not trust caller-supplied tenant IDs or JWT role claims without current membership/revocation checks. Invitations are expiring, single-use, purpose-bound. Device pairing establishes identity but not blanket permissions. Device revocation blocks future and active requests. Prevent IDOR, enumeration and cross-tenant timing/result leakage. CipherDB and application layers both enforce scope.

JWT/session issuer, browser cookie/token model, MFA/SSO, signing-key custody, refresh rotation, device certificates/keys, pair confirmation and recovery are unresolved. Central web session should favor secure HttpOnly cookie protections if browser architecture permits; this remains a recommendation pending design review.

## Central host and CipherDB ownership

The central host runs headlessly under a dedicated service identity. Its browser/API listener exposes only the authenticated application API over configured HTTPS; CipherDB is not a network listener. Under the P1.1.2 recommendation, one central platform process creates and owns the CipherDB instance and private data directory. Browser handlers, domain modules, background jobs and workers receive only typed repository operations; no independently started worker opens the database files. The DB access context is minted only after server-side authentication plus current organization/workspace/resource authorization. Browser tenant IDs remain untrusted selectors. `CipherDB.authenticated_session` in the prototype accepts a test resolver and is not production authentication.

If later evidence justifies a separate engine process, use a distinct OS identity where practical, a local-only authenticated pipe/socket, bounded versioned requests, and explicit readiness/recovery/shutdown handling. Never expose a raw DB endpoint to the LAN. This option is not implemented or selected for production. Headless service startup, TLS termination, secret/key storage, launchd/systemd hardening and service account permissions remain requirements, not tested controls. See `p1-1-2-central-host-and-db-owner.md` and `cipherdb-client-boundary.md`.

## Device capability model

Capabilities are individually named (e.g., model discovery/generation, selected file handle read, screen capture, bounded execution), scoped to device + tenant/user + resource, action, limits and expiry. Grant issuance/revocation is audited. Node validates grants locally and may require fresh local confirmation. Do not expose general-purpose shell, path traversal, arbitrary process execution or directory enumeration. The server routes structured actions; node decides whether its current consent/grant permits them.

## Data/privacy and operational security

- No mandatory external AI; external adapters explicitly configured. No external customer-data logs or training. Default deny egress from central and node except declared connection/update/model download paths with user/operator consent.
- Minimize audit/diagnostics; no prompt/file body by default. Keep content on device until explicit upload. Define residency, retention, deletion/export and legal hold before hosted profile release.
- Protect central CipherDB files/journal/backups with OS service account, encryption/key policy and access controls. Do not log sensitive values in DB diagnostics.
- TLS in transit; secure browser sessions, CSRF/origin protections, CSP and rate limits; device certificate/session replay protection and key rotation.
- Cross-tenant isolation is a release-blocking invariant. Test every API, stream, search, job, backup, audit export, event subscription and device route.

## Required evidence

Threat model review; auth/role and invitation tests; adversarial two-tenant isolation; browser CSRF/XSS/session tests; device pairing/revocation/replay tests; node outbound-only network validation; capability path/shell denial; CipherDB authorization/concurrency/crash/corruption tests; worker escape/resource tests; file/parser/prompt-injection tests; key and backup recovery; egress inspection. All are NOT RUN. Do not claim secure/production/air-gap compatibility without target evidence.
