# Digital Withdrawal Application RAG Ingestion Runbook

## 1. Purpose

This runbook gives Sayak/Aditya a deterministic path to load and validate the Digital Withdrawal application knowledge for the refactored Release-1 SDLC framework. The first execution target is SDLC-01 and SDLC-02; the same corpus is structured for SDLC-03 through SDLC-05.

## 2. Inputs

Required:

- `application_profile/Digital_Withdrawal_Application_Profile_FINAL.yaml`
- `manifests/rag_ingestion_manifest.yaml`
- `manifests/rag_metadata_schema.yaml`
- `docs/DIGITAL-WITHDRAWAL-APPLICATION-SDD.md`
- all enabled files in `knowledge/`

Do not use the original repository as the ingestion root.

## 3. Pre-ingestion validation

1. Run `python optional/validate_pack.py`.
2. Require PASS for:
   - profile identity/version/RAG scope;
   - every manifest file exists;
   - SHA-256 values match;
   - required metadata fields exist;
   - no duplicate `document_id`;
   - no run-specific CR content in ingestable documents;
   - no explicitly excluded legacy endpoints/state strings in ingestable body content.
3. Review `manifests/exclusion_register.csv`.
4. Confirm target environment uses an application-scope filter equivalent to:
   - `application_id = DIGITAL_WITHDRAWAL`
   - `rag_scope_id = digital_withdrawal`

## 4. Ingestion order

Use `ingestion_order` from the manifest. In prototype order:

1. Canonical SDD.
2. Business context/workflow/agent colony.
3. Architecture/API/data/security/RAG/frontend/business rules/NFR.
4. Acceptance evidence last because it is supporting authority.

## 5. Metadata to persist per document/chunk

At minimum:

- `application_id`
- `application_version`
- `rag_scope_id`
- `document_id`
- `title`
- `knowledge_category`
- `consumer_agents`
- `canonicality`
- `source_paths`
- `content_sha256`
- `sensitivity`
- `synthetic_only`

Recommended chunk-level additions:

- `chunk_index`
- heading/section path if supported
- ingestion timestamp
- source pack version/checksum

## 6. Chunking guidance

For compatibility with the current ZIP RAG, the provided optional utility can use the existing 900-character / 140-character-overlap chunker. These are compatibility defaults, not a fixed Release-1 architecture decision.

For the refactored RAG, preserve section boundaries where possible and keep chunks large enough to retain business-rule context. Do not split tabular agent/rule rows in a way that loses the agent/rule identifier.

## 7. Retrieval routing

Use `manifests/agent_retrieval_matrix.csv` as the initial routing policy. All agents use one shared application corpus; `consumer_agents`/category filters narrow retrieval without creating duplicate per-agent stores.

Direct-input chain remains separate from RAG:

- SDLC-01 direct input = CR/CRD.
- SDLC-02 direct input = approved SDLC-01 output.
- SDLC-03 direct input = approved SDLC-02 output.
- SDLC-04/05 direct input = approved SDLC-03 output.

## 8. Post-ingestion validation

1. Count ingested documents and compare with enabled manifest count.
2. Verify every document carries the required application metadata.
3. Run `python optional/smoke_test_zip16_rag.py` as a compatibility check if the original ZIP16 Python environment is available.
4. Execute the queries in `SDLC01_SDLC02_RETRIEVAL_SMOKE_TESTS.md`.
5. Inspect citations/provenance. Returned evidence must resolve to a curated document and its raw `source_paths`.
6. Confirm application filter prevents cross-application retrieval when a second test application is introduced.

## 9. Re-ingestion / refresh rule

Refresh the baseline when an approved application release changes current-state behavior or architecture.

Recommended process:

1. Update Application Profile only if holistic control/context changes.
2. Update canonical SDD and affected curated KB documents.
3. Recompute SHA-256 values.
4. Increment a pack/baseline version.
5. Re-ingest changed documents idempotently by `document_id`.
6. Rerun retrieval tests.

Draft CRs, proposed designs and unapproved agent outputs must not silently overwrite current-state baseline knowledge.

## 10. Completion criteria

The RAG is ready for SDLC-01/02 when all items in `RAG_READINESS_CHECKLIST.md` pass and the retrieval smoke tests return relevant, traceable evidence without raw legacy SDLC implementation material.
