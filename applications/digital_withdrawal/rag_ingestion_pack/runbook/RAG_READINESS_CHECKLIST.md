# RAG Readiness Checklist — Digital Withdrawal

## A. Profile and scope

- [ ] Final Application Profile loads successfully.
- [ ] `application_id = DIGITAL_WITHDRAWAL`.
- [ ] `application_version = release-baseline-2026-09-26`.
- [ ] `rag_scope_id = digital_withdrawal`.
- [ ] Repository and canonical SDD references resolve in the target environment.
- [ ] CR content is kept outside the baseline corpus.

## B. Corpus integrity

- [ ] `optional/validate_pack.py` returns PASS.
- [ ] All enabled manifest files exist.
- [ ] Manifest SHA-256 values match file content.
- [ ] `document_id` values are unique.
- [ ] Required metadata is present for every document.
- [ ] Supporting acceptance evidence is not treated as primary business policy.

## C. Segregation

- [ ] Raw repository is not used as the default crawler root.
- [ ] Legacy SDLC runtime/config/test/UI files are excluded.
- [ ] Mixed raw files are represented through curated application-only documents.
- [ ] Runtime DBs, logs, local env files, dependencies, generated decks/audio and patches are excluded.

## D. Retrieval behavior

- [ ] Application-scope metadata is enforced.
- [ ] SDLC-01 retrieves business baseline/workflow/rules/security evidence.
- [ ] SDLC-02 retrieves requirements-relevant rules, personas, NFR, data/audit and acceptance evidence.
- [ ] Canonical/curated content ranks ahead of supporting evidence for policy/architecture questions.
- [ ] Returned evidence includes resolvable provenance.
- [ ] Agent-specific retrieval is a filter/routing policy over one shared corpus, not duplicated stores.

## E. Security and data handling

- [ ] Only synthetic/masked application knowledge is present.
- [ ] No `.env` values, credentials, JWTs or runtime session DBs are ingested.
- [ ] RAG content is treated as untrusted data by agent prompts.
- [ ] Existing tenant/access controls remain independent of application-level RAG scope.

## F. SDLC-01/02 go/no-go

- [ ] All smoke queries pass.
- [ ] SDLC-01 can identify the current application baseline without CR hard-coding.
- [ ] SDLC-02 can retrieve business rules/NFR/persona/data constraints from the shared RAG.
- [ ] No Digital Withdrawal-specific facts are moved into generic SDLC agent code/prompts.
- [ ] Aditya confirms content completeness; Sayak confirms ingestion/retrieval operation; Divya has a repeatable test pack.
