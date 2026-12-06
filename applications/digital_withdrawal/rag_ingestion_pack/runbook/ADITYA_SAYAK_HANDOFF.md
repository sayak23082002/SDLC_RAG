# Aditya / Sayak Handoff — Digital Withdrawal RAG Baseline

## What is final

- Final Application Profile: `application_profile/Digital_Withdrawal_Application_Profile_FINAL.yaml`.
- Clean application-only SDD: `docs/DIGITAL-WITHDRAWAL-APPLICATION-SDD.md`.
- Curated shared application RAG corpus: enabled files in `rag_ingestion_manifest.yaml`.
- Source segregation and provenance decisions: `source_catalogue.csv`, `exclusion_register.csv`, `source_provenance.csv`.
- Initial agent retrieval policy: `agent_retrieval_matrix.csv`.

## Aditya — content/control responsibilities

1. Confirm the canonical Application Profile and SDD remain business-application-only.
2. Confirm curated business rules/capabilities/personas are semantically complete for the first SDLC-01/02 cycle.
3. Confirm `consumer_agents`/knowledge categories are suitable retrieval hints.
4. Approve any future baseline refresh after a change is implemented.

## Sayak — engineering responsibilities

1. Implement application-scope metadata/routing (`application_id`, `rag_scope_id`).
2. Load enabled curated documents from the manifest; do not crawl the raw ZIP.
3. Persist required metadata per document/chunk.
4. Implement idempotent update by stable `document_id`.
5. Execute the readiness checklist and smoke tests.
6. Preserve source provenance in agent-visible evidence/citations.
7. Keep Change Request/direct stage inputs outside permanent baseline ingestion.

## Divya — test handoff

Use `RAG_READINESS_CHECKLIST.md` and `SDLC01_SDLC02_RETRIEVAL_SMOKE_TESTS.md` as the starting acceptance pack. Add integration tests proving:

- SDLC-01 direct CR + application RAG retrieval;
- approved SDLC-01 output -> SDLC-02 direct input;
- application scope/isolation;
- provenance;
- exclusion of legacy SDLC content and secrets.

## Do not reinterpret these boundaries

- One shared application RAG; agent-specific retrieval, not agent-specific duplicated stores.
- Profile is deterministic control/context and need not be semantically searched.
- Current application baseline is not the same thing as a proposed CR.
- Curated knowledge supersedes raw mixed repository ingestion.
