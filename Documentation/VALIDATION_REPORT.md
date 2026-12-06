# Validation Report - Consolidated Release 1 RAG Build

Date: 17 October 2026

## Executed successfully in the build environment

- Authoritative outer Application Profile SHA-256 compared with bundled `application_profile.yaml`: exact match.
- Bundled curated ingestion-pack controls/content compared with `Digital_Withdrawal_RAG_Ingestion_Pack_FINAL.zip`: source files/controls match; only an empty source `reports/` directory is not material to ZIP runtime behavior.
- `python -m rag.cli validate`: passed.
- Retrieval matrix validation: SDLC-01 through SDLC-05 present; all priority documents exist and are permitted by manifest `consumer_agents`.
- Default section-aware chunk generation: 13 documents -> 220 chunks at 900/140 settings.
- Generic code scan: no Digital Withdrawal business rules, document IDs, Beneficiary Nomination logic or ZIP16 runtime references in `rag/`.
- Python compilation: passed.
- `python -m pytest -q`: **13 passed**.

### Automated coverage executed

1. Profile/manifest/schema/hash validation.
2. Retrieval-matrix/document/consumer alignment.
3. Default 220-chunk generation.
4. Hierarchical heading-path generation.
5. Invalid chunk overlap rejection.
6. Profile/manifest mismatch rejection.
7. No Beneficiary Nomination or selected legacy SDLC markers in baseline curated corpus.
8. Ollama embedding dimension mismatch rejection.
9. Ingestion/idempotency/metadata/agent scalar flags using the in-memory Chroma-compatible test double.
10. Changed-document re-ingestion and stale-chunk removal.
11. Runtime activation of Agent Retrieval Matrix and priority ranking.
12. Application-scope and agent allow-list leakage prevention, including a synthetic second application record.
13. Structured evidence contract / positive retrieval.
14. Logical export/import round trip with application/model/dimension/checksum validation.
15. Explicit confirmation for destructive rebuild/replace-import.

## Not executed in this build environment

The container does not provide a live target Ollama service or installed/running ChromaDB service. Therefore the following are deliberately **not claimed as passed here**:

- live `mxbai-embed-large` embedding generation from Ollama;
- live 1024-dimension response from the target AVD Ollama instance;
- live Chroma PersistentClient/HTTP insertion and retrieval;
- live all-agent smoke retrieval against the target AVD;
- performance/load/failure-injection testing.

These are covered by the team AVD runbook and installation guide and must pass before final operational acceptance.

## Final build status

**Code/configuration compliance: PASS for the Release 1 prototype baseline.**

**Target-environment operational acceptance: PENDING live AVD execution.**
