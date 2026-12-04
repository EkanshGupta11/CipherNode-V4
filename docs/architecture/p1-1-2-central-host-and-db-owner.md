# P1.1.2 central headless host and CipherDB owner boundary

**Status:** architecture recommendation for P1.2, pending product-owner approval. This document defines no deployed service and does not promote the P1.1.1 proof to production status.

## Product topology

```text
Windows / macOS / Linux browser
        │ HTTPS + authenticated web session
        ▼
Headless central CipherNode host on macOS ARM64 (initial target)
  browser API + identity/membership + authorization + domain services
        │ trusted typed database-client boundary (in-process initially)
        ▼
CipherDB engine; one owning process and one authoritative data directory

Optional paired Device Node on a user's computer ── outbound authenticated channel ──► host
```

The browser is the ordinary client and does not require a native CipherNode GUI or Device Node. The browser sends user requests only to the central HTTPS API. The host derives organization/workspace scope from verified identity and current membership. The CipherDB directory and any internal engine endpoint are inaccessible to browsers, Device Nodes, and LAN clients. CipherDB is product-owned and packaged within the CipherNode deployment; no external database or fallback is introduced.

Compatibility claims have three separate dimensions:

| Dimension | Initial target / scope | Evidence state |
|---|---|---|
| Central server OS | macOS ARM64 on Mac mini/Mac Studio; Linux is an architecture target | macOS/Linux **NOT RUN**; Windows is only the current development and prototype test host |
| Browser client OS | Modern browsers on Windows, macOS, and Linux | Browser matrix and workflow **NOT RUN**; OS here describes the browser device, not the server |
| Optional Device Node OS | Windows, macOS, Linux for local capabilities when installed | Not implemented or tested in this phase; never required for ordinary browser access |

A Windows or Linux laptop using a browser against a Mac-hosted service is a browser-client compatibility case, not a Windows/Linux server deployment.

## CipherDB owner decision analysis

The P1.1.1 experiment already enforces one writable directory owner with an OS-held lock. Within that owner, operations use one process-local reentrant lock and commits serialize through one journal append path. The experiment includes threaded write measurements and tests for a second process being rejected. It does not provide platform API throughput, multi-user workload, service-failure, upgrade, or macOS/Linux evidence. Therefore the proof establishes the single-owner constraint, not a product-scale engine boundary.

| Concern | In-process engine in central platform process | Separately supervised local CipherDB process |
|---|---|---|
| Failure isolation | Platform process failure also stops engine; OS releases ownership lock and next startup runs recovery | Engine faults can be isolated from web process, but host/service restart coordination and client reconnection are required |
| Concurrency / multi-user | Many concurrent HTTP requests can share one owner and typed library; engine serializes conflicting commits. No multiple process owner | Many platform callers can multiplex to one engine endpoint; single-writer serialization remains unless engine itself changes. Separate process alone does not add transaction parallelism |
| Lifecycle / recovery | One service lifecycle, simple startup ordering; application restart reopens and recovers the store | Requires supervisor, readiness and health integration, restart policy, protocol lifecycle, shutdown drain, socket cleanup and independent recovery reporting |
| Upgrade / migrations | Platform release coordinates engine code and migrations; rollback compatibility must be designed | Engine can be upgraded separately, but protocol/catalog compatibility and coordinated schema migration become mandatory |
| Security | Same service identity can access DB files; protect directory permissions and never expose the library API to clients | Stronger boundary only if a separate OS identity owns the directory and a private authenticated IPC endpoint mediates access; a child running with the same identity provides limited privilege separation |
| Operational complexity | Lower; no new executable, port, socket protocol or supervisor contract | Higher packaging, diagnostics, protocol/version negotiation, restart and support burden |
| OS portability | Python-level API avoids inventing IPC transport now; filesystem/lock behavior still requires native target tests | Local named pipes/Unix sockets and service managers differ across Windows, macOS and Linux; all require native validation |

### Recommendation

For the first central-platform vertical slice (P1.2), recommend **A: a product-owned CipherDB library instantiated once by one central platform process**. Keep it behind a narrow typed client/repository boundary so that modules and browser-facing code do not acquire engine internals. The host can serve multiple concurrent users and requests through that central process; it must not start independent database instances in route handlers, application workers, background jobs, or per-tenant services. Concurrent transactions use the engine's documented isolation/conflict handling, not multiple owners.

This recommendation follows the current modular-monolith deployment direction and the available proof. No evidence shows that IPC would improve reliability or required throughput, and the existing prototype deliberately serializes writes either way. A separately supervised process is a future alternative only if measured platform workloads, crash containment, independent upgrades, or a distinct OS-service identity justify its added protocol and lifecycle. It must remain local-only, with a private OS-protected transport and exactly one owner. It must never bind to a LAN or public interface. No process-boundary choice is product-owner-approved yet.

The recommendation accepts shared-process failure fate and is not a production reliability claim. The initial deployment recommendation assumes one central platform process. If measurements later require multiple web-worker processes, they cannot route to an in-process library across process boundaries: either add a single database-owner process/library host and a private IPC client boundary for every worker, or retain one platform process. Never let each worker independently open the data directory. The first slice should prefer one central application process until workload evidence requires more.

## Headless host lifecycle contract

- **Startup:** load validated configuration and secrets; establish restrictive service identity and data-directory permissions; initialize logging; open CipherDB exactly once; allow it to validate format/catalog and recover; run only approved, versioned application migrations; expose readiness only after all required startup gates succeed. Corrupt, incompatible, or unavailable storage fails startup/readiness closed. No fallback store or silently degraded write mode.
- **Headless operation:** service must start at boot and run without display, GUI, logged-in desktop, monitor, or interactive prompts. Browser traffic is served by the central host over the configured secure endpoint.
- **Shutdown:** stop accepting new work; cancel or finish requests according to their deadlines; drain active transactions; acknowledge only commits whose declared durability point completed; close CipherDB and release the owner lock. A forced termination relies on journal recovery and is not equivalent to graceful shutdown.
- **Health/readiness:** liveness reports only process responsiveness. Readiness also checks that CipherDB is open and recovered and that required application initialization completed. Public health responses disclose no filesystem paths, tenant data, prompts, or secrets. Authenticated operator diagnostics may include format/catalog versions, sequence, owner state, recovery actions, and safe error codes.
- **Failure:** if the database becomes unavailable or requires recovery, readiness drops and writes stop. Return a bounded generic unavailable error to clients; preserve a safe correlation ID for operator diagnostics. Never switch to an alternate database or claim an uncertain commit was rolled back.
- **Configuration/secrets:** data path, bind address, TLS/certificate configuration, limits, service identity, logging level, and startup migration policy are explicit validated settings. Secrets are not in source, browser bundles, command-line arguments, or logs. Select an OS secret store or tightly permissioned service-readable secret file in deployment design; exact custody and rotation remain open.
- **Network:** browser/API endpoint uses authenticated HTTPS with secure session controls. Bind only to the intended organization network interface or an explicitly configured TLS reverse proxy. A proxy must pass authenticated identity safely and must not let caller headers impersonate principals. CipherDB is in-process in the recommendation and has no port. If a future process boundary is approved, it uses a local-only protected pipe/socket with service identity and protocol authentication.
- **Multiple users:** one host serves many organizations, workspaces, users and requests. Authentication and current membership checks happen server-side for every operation. Requests may execute concurrently, but the engine owns commit serialization, transaction conflicts, bounded work and cancellation.
- **Backups:** application operator APIs invoke CipherDB's consistent snapshot/restore/diagnostics boundary. Backup output is treated as sensitive, stored under separate access/retention/key policy, verified before restore, and restored to a fresh isolated destination. No browser receives filesystem paths or snapshot capabilities directly.

## Service manager requirements (not implemented or tested)

The eventual macOS package needs a signed/reviewed headless executable and a `launchd` LaunchDaemon/service definition with an explicit service account, restrictive data/log paths, boot-time start, keep-alive policy, controlled environment, graceful stop timeout, and logs/diagnostics visible to administrators. It must not depend on a logged-in user's LaunchAgent or GUI session.

The Linux profile needs a `systemd` unit with a dedicated unprivileged service user, protected writable paths for database/config state, restrictive filesystem/device/network settings consistent with actual dependencies, startup ordering, restart policy, readiness/shutdown integration, and journal/structured-log policy. Neither service definition nor OS hardening profile is implemented by this task.

## Evidence and follow-up

The P1.1.1 Windows proof remains experimental. Its cross-process lock test proves only that a second prototype process is rejected on the current Windows host; its thread tests do not establish product API capacity. macOS ARM64 and Linux are **NOT RUN**. P1.2 must implement central identity and membership before any real trusted DB session contract is wired, then validate one owner under concurrent tenant workloads. See `cipherdb-client-boundary.md` for the typed internal access contract.

Unresolved owner decisions: approve the in-process recommendation; decide whether the first product deployment uses one platform process or requires multiple API workers; define supported browser/TLS/reverse-proxy matrix; select secret/key custody; set headless service update/rollback and backup retention policies; establish workload, latency, memory and recovery targets from measurements; validate macOS ARM64 before deployment claims; and determine Linux server support level from native testing.
