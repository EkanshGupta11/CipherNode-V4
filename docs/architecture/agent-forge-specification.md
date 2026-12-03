# Agent Forge — preliminary architecture specification

**Status:** proposal based on confirmed product intent; not implementation or owner approval. Agent Forge is outside P1.1. The implementation direction below is provisional and must be validated in the knowledge/RAG phase.

## Confirmed intent

Users may authorize a Forge creation or update operation to research approved internet sources and build a reusable subject specialist knowledge layer. A Forge Instance can be saved, activated or deactivated explicitly, and multiple instances are intended. Ordinary local inference must not need continuous internet access. Refresh creates a traceable version and preserves older versions. Answers using an active instance should identify relevant sources. Tenant, organization and workspace permissions apply. Legal material needs jurisdiction, applicable dates, source authority, coverage gaps, conflicts, amendments and supersession represented. These are user requirements, not claims about current implementation.

## Proposed lifecycle

1. An authorized user creates a draft with subject, scope, jurisdiction (where relevant), source policy and research period. Server checks tenant/workspace role and records the approval and bounded egress grant.
2. An isolated ingestion worker retrieves only allowed sources while that operation is active. It records source URL, publisher, retrieval time, document/version identity, effective dates, license/usage terms and content hash. Redirects, domains, size, duration and egress are constrained by a future policy.
3. Parsing and indexing produce an immutable candidate version with source/document references, metadata, provenance, coverage notes, conflicts and warnings. A user reviews and publishes the candidate; publication never overwrites a prior version.
4. Activation is an explicit user/session reference to a specific published version. Deactivation removes that reference. Retrieval filters by tenant/workspace permission and active version, and returns source references for answer attribution. No active Forge means normal base-model behavior.
5. Refresh creates a new draft/version, compares source changes and records superseded/amended relationships. Failure leaves the previous published version usable.

## Storage and security direction

CipherDB should hold tenant/workspace-owned Forge identities, immutable version metadata, activation references, provenance/source records, document references, retrieval/index versions, review/approval state, lifecycle events and permission policy identifiers. Source bodies and parsed artifacts may require a bounded artifact/document subsystem with CipherDB references and content hashes; the storage boundary, encryption, retention and deletion semantics remain open. Retrieval/index version activation must be transactional. Future vector values/indexes belong to CipherDB's later DB-02/K-03 phase and must use the same tenant filters, commit/recovery and index-version switch rules. No vector indexes are included in P1.1.

Internet egress is denied by default and scoped to an explicit Forge create/update job, approved source policy, bounded worker and duration. Ordinary inference and retrieval are local operations. Retrieved content is untrusted input, cannot modify system policy, and must not trigger tools or further egress. Logs should capture job/source metadata and decisions without copying sensitive document bodies or prompts by default. Licensing, copyright, robots/access conditions and retention need explicit policy before ingestion is enabled.

## Legal content metadata

Where a Forge covers law, records should represent jurisdiction and sub-jurisdiction, issuing authority, source class/authority, publication and effective dates, document/version identifiers, amendments, repeal/supersession, applicable date range, conflicts, coverage scope/gaps and retrieval provenance. Source ranking and conflict treatment require legal domain validation. No Forge can claim complete or universal legal coverage without a defined and verified source universe.

## Proposed requirements and phase mapping

These new IDs supplement the existing matrix and do not change any existing requirement ID.

| ID | Proposed requirement | Proposed phase |
|---|---|---|
| AF-01 | Authorized, bounded Forge create/update workflow with default-deny internet egress and auditable approval | P3 design; later Forge implementation phase after policy approval |
| AF-02 | Immutable, reusable, versioned Forge Instances with explicit publish, activation and deactivation | P3 design; later Forge implementation phase |
| AF-03 | Source provenance, license, retrieval/effective dates and document/version references retained | P3 document provenance; later Forge implementation phase |
| AF-04 | Tenant/workspace permissions apply to Forge lifecycle, versions, retrieval and activation references | P1.2 identity foundation; P3 retrieval; later Forge implementation phase |
| AF-05 | Forge retrieval can be extended with transactional CipherDB vector/index versions and source attribution | P3 (DB-02/K-03), contingent on measured/approved vector design |
| AF-06 | Legal Forge metadata represents authority, jurisdiction, applicable dates, amendments, conflicts, supersession and coverage gaps | P3 schema design; later Forge implementation phase |

## Explicit non-goals and unresolved decisions

P1.1 does not implement Forge, crawling, ingestion, legal advice, a source registry, vector storage, embeddings or activation UI. Fine-tuning/model-weight changes are not the proposed default; a versioned retrieval package is. Unresolved: supported source universe, egress approvals, worker isolation, licensing/copyright policy, retention/deletion, legal authority ontology, review process, refresh cadence, multi-instance composition/ranking, artifact storage, embedding/runtime choices, activation precedence and answer citation UX. These need owner and domain approval before implementation.
