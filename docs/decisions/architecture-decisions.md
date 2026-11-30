# Architecture decisions and open decisions

Date: Phase 0.6 re-baseline. Requirements corrected by product owner are authoritative. Recommendations below remain proposals; no unstated approval is inferred.

## Confirmed constraints

- Product is web-first and multi-tenant from the beginning; browser is primary UI; native cross-platform Device Node is required for Windows, macOS and Linux product scope.
- Central platform/control plane + authenticated outbound Device Node + integrated product-owned CipherDB.
- No PostgreSQL, pgvector, SQLite or hidden database fallback. CipherDB is a real database subsystem, not a JSON wrapper.
- Tauri is not assumed as primary UI; optional desktop wrapper only by decision.
- Preserve all features and IDs; J-02 future V2 remains deferred.
- Local-first Ollama adapter discovers IDs/capabilities; no mandatory external AI APIs, external customer-data logging or training.
- No unrestricted central device filesystem/shell; untrusted code not in API process; no air-gap claim before full evidence.

## Proposed ADR directions (not implementation approvals)

### ADR-001 Modular central platform
One Python/FastAPI modular monolith hosts central product modules. Separate Device Node and constrained workers exist for local capability/security/resource boundaries. No domain microservice fleet. Trade-off: central scaling/availability and noisy-neighbor controls need decisions.

### ADR-002 Browser-first + Device Node
React/TypeScript browser app is primary. Native node is required and opens authenticated outbound sessions; pairing, revocation and scoped capability grants mediate local models/files/hardware and later desktop/execution. Device framework/protocol/key custody are open.

### ADR-003 CipherDB
CipherDB is integrated product-owned durable typed database. V1 deliberately limited; spec at `../architecture/cipherdb-specification.md`. SQL/PostgreSQL compatibility, replication/clustering and advanced features are non-goals unless approved. Vector storage/indexing comes in RAG phase in same engine. Engine language, on-disk format, protocol and transaction semantics remain open.

### ADR-004 Tenant-first security
Org/user/workspace/membership/invitation/device/role records and server-derived tenant checks exist from first slice. No later retrofit. Defense in depth across API and CipherDB; tenant isolation blocks release on any failure.

### ADR-005 Local inference boundary
Ollama initial local adapter on paired nodes; discovery/capability negotiation only. External providers disabled until explicit configuration and policy approval.

### ADR-006 Optional desktop wrapper and scientific packs
No required Tauri wrapper. Heavy scientific/GPU dependencies remain optional or isolated. Both choices preserve proposed scope while reducing mandatory install burden; exact packaging is unresolved.

## Requirements and proposal distinction

The product-owner corrections in `requirements-matrix.md` are confirmed constraints for planning. Defaults such as hosted/self-hosted deployment topology, device protocol, CipherDB file format, browser session model, offline queues and conflict resolution are recommendations pending explicit owner disposition. Compatibility claims remain unverified.

## Decision register

See `phase-1-product-decisions.md`. All product decisions use PD-01 onward, avoiding collision with existing Desktop Pilot requirement IDs D-01/D-02. No approval is recorded in that register.

## Repository structure proposal

```text
apps/web/       platform/       device-node/       cipherdb/
workers/        tests/          docs/{requirements,architecture,decisions,roadmap,testing}/
```

Grow with real vertical slices only; no empty directories. Further conceptual module map lives in system architecture.
