# Digital Withdrawal RAG Pack - Validation Report

**Scope:** Release-1 application-only Digital Withdrawal knowledge baseline for SDLC-01 through SDLC-05.  
**Immediate phased consumers:** SDLC-01 and SDLC-02.

## 1. Structural validation

```
PASS: 13 ingestable curated documents validated; profile scope and hashes consistent.
```

The validation checks that:

- the copied Application Profile is scoped to `DIGITAL_WITHDRAWAL`;
- `application_version` is `release-baseline-2026-09-26`;
- `rag_scope_id` is `digital_withdrawal`;
- all ingestable curated files exist;
- every ingestable document has required manifest metadata;
- manifest SHA-256 hashes match the actual curated content;
- no duplicate `document_id` exists;
- known legacy SDLC runtime identifiers and the Beneficiary Nomination CR are absent from ingestable baseline content.

## 2. Compatibility retrieval smoke test

The existing ZIP RAG implementation was used only as a compatibility harness to test whether the curated pack retrieves the intended evidence. It is **not** prescribed as the final Release-1 RAG architecture.

```
R01 PASS top3=['DW-KB-001', 'DW-SDD-001', 'DW-KB-009']
R02 PASS top3=['DW-KB-002', 'DW-SDD-001', 'DW-KB-001']
R03 PASS top3=['DW-SDD-001', 'DW-KB-004', 'DW-KB-007']
R04 PASS top3=['DW-KB-007', 'DW-SDD-001', 'DW-KB-006']
R05 PASS top3=['DW-KB-002', 'DW-SDD-001', 'DW-KB-001']
R06 PASS top3=['DW-KB-009', 'DW-SDD-001', 'DW-KB-007']
R07 PASS top3=['DW-SDD-001', 'DW-KB-007', 'DW-KB-006']
R08 PASS top3=['DW-SDD-001', 'DW-KB-012', 'DW-KB-007']
R09 PASS top3=['DW-KB-010', 'DW-SDD-001', 'DW-KB-001']
R10 PASS top3=['DW-SDD-001', 'DW-KB-008', 'DW-KB-007']
PASS: 10 retrieval smoke tests
```

## 3. Baseline segregation check

The curated `docs/` and `knowledge/` folders were scanned for known raw legacy SDLC identifiers and the prototype Beneficiary Nomination CR name. No hits were found.

## 4. Result

**PASS for prototype ingestion hand-off.**

Aditya/Sayak should ingest only the documents enumerated in `manifests/rag_ingestion_manifest.yaml` (or the equivalent JSON/JSONL records) and should not crawl the source ZIP directly.
