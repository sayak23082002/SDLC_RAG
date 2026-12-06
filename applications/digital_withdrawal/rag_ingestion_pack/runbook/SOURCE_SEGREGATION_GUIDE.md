# Source Segregation Guide

## Objective

Prevent the co-located legacy SDLC implementation in the source ZIP from becoming Digital Withdrawal application knowledge.

## Operating rule

**Do not crawl or ingest the raw repository wholesale.** Ingest the curated pack listed in `manifests/rag_ingestion_manifest.yaml`. Raw repository files are evidence/provenance for recuration, not default ingestion inputs.

## Source decisions

- `CURATE` — authoritative application content was used to construct curated knowledge.
- `FILTER_CURATE` — source contains both useful application content and material outside the business-application baseline; only filtered application facts were retained.
- `CURATE_SUPPORT` — supporting test/release/remediation evidence; lower authority than current executable code.
- `FILTER_OR_SKIP` — mixed/older source; use only when recuration needs corroboration.
- `EXCLUDE` / `EXCLUDE_DERIVATIVE` — never use as baseline application RAG input.

See `manifests/source_catalogue.csv` for meaningful source-by-source decisions and `manifests/exclusion_register.csv` for explicit exclusion/filter rules. `repository_inventory_full.csv` is a forensic inventory only.

## Mixed-source rule

When a raw source mixes business-application and old SDLC-framework content, do not attempt broad automatic chunk filtering. Use the curated application-only documents in this pack. If a future recuration is required, re-extract only the application sections and validate them against current executable code.

## Source-of-truth precedence

1. Executable current code and current database schema.
2. Current automated tests and release audit.
3. Current technical blueprint, filtered to business-application content.
4. Developer/runtime documentation.
5. Older design/remediation material only when consistent with current implementation.

## Change-request boundary

A new CR is direct run input to SDLC-01. It does not belong in the permanent application baseline until the implementation is approved and the application profile/SDD/RAG baseline is formally refreshed.
