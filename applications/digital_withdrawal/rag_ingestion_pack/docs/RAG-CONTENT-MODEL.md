# Digital Withdrawal RAG Content Model

## Purpose

This document defines the curated application-knowledge model used for the Digital Withdrawal baseline. It is an ingestion design aid; the authoritative application-control metadata remains in the Application Profile.

## Knowledge categories

| Category | Curated document | Primary purpose |
|---|---|---|
| Solution design | `DW-SDD-001` | Canonical current-state business-application SDD |
| Business context | `DW-KB-001` | Purpose, capabilities, personas and business boundary |
| Business workflow | `DW-KB-002` | End-to-end workflow, routes, states and hard stops |
| Business agents | `DW-KB-003` | AG-00 through AG-15 responsibilities and invariants |
| Architecture | `DW-KB-004` | Services, components, technology and deployment |
| API/interfaces | `DW-KB-005` | Browser/BFF/API/identity contracts |
| Data/persistence | `DW-KB-006` | Business schema, state, reports and hash-linked audit |
| Security/governance | `DW-KB-007` | Identity, tenancy, roles, approval and security controls |
| RAG/evidence | `DW-KB-008` | Current application retrieval, evidence and LLM behavior |
| Frontend/UX | `DW-KB-009` | Member, admin and approver journeys |
| Acceptance evidence | `DW-KB-010` | Current-state test/release evidence; supporting authority |
| Business rules | `DW-KB-011` | Deterministic rules, thresholds and execution constraints |
| NFR/production boundary | `DW-KB-012` | Sandbox limitations and production adoption constraints |

## Authority levels

1. `canonical_curated` — preferred current-state design baseline (`DW-SDD-001`).
2. `curated` — application facts distilled from current code and authoritative sources.
3. `supporting_curated` — acceptance/release evidence; used to corroborate behavior, not redefine policy.

## Retrieval rules

- Always scope by `application_id = DIGITAL_WITHDRAWAL` and `rag_scope_id = digital_withdrawal`.
- Prefer canonical/curated content over supporting evidence when claims conflict.
- Use `consumer_agents` as a retrieval hint/filter, not as a separate physical RAG store.
- Preserve source provenance in every returned citation/evidence reference.
- Do not add run-specific Change Requests to this baseline corpus.
- After a change is implemented and approved, refresh the application baseline deliberately rather than automatically promoting draft CR content.

## Metadata model

The minimum metadata contract is in `manifests/rag_metadata_schema.yaml`. The actual ingestion list and SHA-256 content integrity values are in `manifests/rag_ingestion_manifest.yaml`.
