# Digital Withdrawal Application RAG Ingestion Pack

## Purpose

This pack is the **clean, application-only knowledge baseline** for the Digital Withdrawal reference application used by the refactored Release-1 SDLC framework.

It was curated from the attached Digital Withdrawal repository against the final Application Profile:

- `application_id`: `DIGITAL_WITHDRAWAL`
- `application_version`: `release-baseline-2026-09-26`
- `rag_scope_id`: `digital_withdrawal`
- canonical SDD: `docs/DIGITAL-WITHDRAWAL-APPLICATION-SDD.md`

The pack is intended to let Aditya and Sayak proceed without re-interpreting the mixed ZIP16 repository.

## Architectural rule

**Application Profile = deterministic application control/context.**  
**Application RAG = detailed application knowledge/evidence.**  
**Change Request = run-specific input, not baseline RAG knowledge.**

The Beneficiary Nomination change request is therefore intentionally **not embedded in these RAG documents**.

## Curation rule

The source repository contains both:

1. Digital Withdrawal business-application implementation; and
2. legacy/hard-wired SDLC-framework implementation.

Only the first category is part of this pack.

Mixed source files were filtered to application-only content. Legacy SDLC agents, SDLC APIs/UI/configuration/persistence and SDLC-only tests were explicitly excluded.

## Source-of-truth precedence

When repository sources differed, this pack uses the following precedence:

1. **Executable current code and current database schema**
2. **Current automated tests and 26-Sep-2026 release audit**
3. **Current technical blueprint, filtered to business-application content**
4. **Developer/runtime documentation**
5. **Older solution-design artifacts only when consistent with current implementation**

Example: an older design document refers to an intake/resume concept, but the executable current application does not implement a general business-workflow resume capability. The curated baseline therefore does not assert it.

## Folder structure

- `application_profile/` — final authoritative profile copied verbatim
- `docs/` — canonical clean application SDD
- `knowledge/` — curated RAG-ready knowledge documents
- `manifests/` — ingestion manifest, metadata, source catalogue, traceability and exclusion decisions
- `runbook/` — ingestion/validation instructions and SDLC-01/02 retrieval tests
- `optional/` — validation and ZIP16-compatible reference ingestion utilities
- `Digital_Withdrawal_RAG_Ingestion_Control_Workbook.xlsx` — consolidated source, exclusion, retrieval, traceability and ingestion-control workbook
- `VALIDATION_REPORT.md` — structural and retrieval smoke-test evidence

## Recommended prototype ingestion order

1. `docs/DIGITAL-WITHDRAWAL-APPLICATION-SDD.md`
2. `knowledge/DW-KB-001_business_context_and_capabilities.md`
3. `knowledge/DW-KB-002_business_workflow_and_state_model.md`
4. `knowledge/DW-KB-003_business_agent_colony.md`
5. `knowledge/DW-KB-004_architecture_components_and_deployment.md`
6. `knowledge/DW-KB-005_api_and_interface_contracts.md`
7. `knowledge/DW-KB-006_data_persistence_and_audit.md`
8. `knowledge/DW-KB-007_security_identity_tenancy_governance.md`
9. `knowledge/DW-KB-008_rag_evidence_and_llm_behavior.md`
10. `knowledge/DW-KB-009_frontend_personas_and_journeys.md`
11. `knowledge/DW-KB-011_business_rules_and_constraints.md`
12. `knowledge/DW-KB-012_nonfunctional_and_production_boundaries.md`
13. `knowledge/DW-KB-010_acceptance_and_current_state_evidence.md` (supporting evidence)

## Prototype scope

The pack is sufficient for the first phased implementation of:

- SDLC-01 Source Intake
- SDLC-02 Requirements & User Stories

and is structured to support:

- SDLC-03 Solution Architecture
- SDLC-04 Backend / API Design
- SDLC-05 Frontend / Component Design

## Important implementation note

The current ZIP16 RAG is scoped mainly by `tenant_id + collection`. The final Application Profile introduces the logical application scope `digital_withdrawal`. The new framework should preserve that application scope in metadata/routing rather than depend on free-form search to infer application identity.

## Do not ingest

Do not point the new RAG crawler at the entire raw repository. Follow `manifests/exclusion_register.csv` and `manifests/source_catalogue.csv`.
