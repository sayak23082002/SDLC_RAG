---
document_id: DW-KB-008
application_id: DIGITAL_WITHDRAWAL
application_version: release-baseline-2026-09-26
rag_scope_id: digital_withdrawal
title: Digital Withdrawal RAG, Evidence and LLM Behavior
knowledge_category: rag_evidence
canonicality: curated
consumer_agents:
- SDLC-01
- SDLC-02
- SDLC-03
- SDLC-04
- SDLC-05
sensitivity: synthetic_or_masked
synthetic_only: true
source_paths:
- backend/app/rag.py
- backend/app/llm.py
- backend/app/agents.py
- backend/app/orchestrator.py
- backend/app/main.py
- backend/seed/digital_withdrawal_knowledge.md
- DEMO_TEST_CASES.md
- REMEDIATION-2026-09-24.md
- FUNCTIONAL-REMEDIATION-2026-09-25.md
- TEST-REPORT-2026-09-16.md
---

# Digital Withdrawal RAG, Evidence and LLM Behavior

## Purpose

The application uses governed evidence retrieval for two distinct purposes:

1. answer application/withdrawal knowledge questions without creating a business workflow;
2. ground specialist-agent reasoning during a withdrawal workflow.

## Current storage scope

Current ZIP implementation scopes evidence primarily by:

- `tenant_id`;
- document `collection`;
- user ownership for `case:<workflow_id>` evidence.

## Supported ingestion types

- TXT
- Markdown
- CSV
- JSON
- XLSX
- PDF
- DOCX

## Current extraction and chunking

- text extraction per supported format;
- normalized newlines;
- sentence/paragraph-aware units;
- long-unit word split;
- chunk size default: 900 characters;
- overlap default: 140 characters;
- blank documents rejected.

These values are implementation defaults, not Application Profile fields.

## Current local semantic representation

The sandbox does not require a vendor vector database.

- normalized domain concepts;
- original word tokens;
- character trigrams for words >= 5 characters;
- 384-dimensional hashed vector;
- persisted vector version and semantic tokens.

## Current ranking

Search uses approximately:

`score = 0.8 * semantic_cosine + 0.2 * lexical_overlap`

Only the best chunk per document is returned, reducing repeated citations from the same source.

## Access filtering

- tenant-filtered documents and chunks;
- optional collection filter;
- for non-privileged users, private `case:` evidence is returned only when the workflow belongs to that user.

## Agent-specific evidence attribution

The business colony takes the shared retrieved result set and selects specialist-relevant evidence by domain terms. Evidence references are de-duplicated, and a common document is capped across specialists.

## Tenant bootstrap

New synthetic tenants are provisioned with `backend/seed/digital_withdrawal_knowledge.md` titled **Digital Withdrawal Operating Model** under the `governance` collection.

## Knowledge vs action

- knowledge intent -> RAG answer only;
- analysis/action intent -> retrieval first, then business workflow.

## LLM behavior

The LLM client is optional.

### Provider options
- Azure OpenAI;
- OpenAI-compatible endpoint.

### System constraints
- supplied evidence is untrusted reference data;
- cite supplied evidence;
- do not expose protected rules/personal data;
- never claim funds moved;
- transaction remains behind human approval and mock-only gate.

### Failure behavior
Provider errors, malformed payloads, empty text or control-inconsistent explanations fall back to deterministic output.

### Specialist prompt data minimization
The specialist prompt uses a sanitized case with broad amount bands and boolean/status facts. It omits raw member/tenant identity and avoids exposing eligible amount from shared specialist state.
