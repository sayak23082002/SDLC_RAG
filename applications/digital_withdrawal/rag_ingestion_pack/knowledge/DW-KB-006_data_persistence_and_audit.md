---
document_id: DW-KB-006
application_id: DIGITAL_WITHDRAWAL
application_version: release-baseline-2026-09-26
rag_scope_id: digital_withdrawal
title: Digital Withdrawal Data, Persistence and Audit Model
knowledge_category: data_persistence
canonicality: curated
consumer_agents:
- SDLC-02
- SDLC-03
- SDLC-04
sensitivity: synthetic_or_masked
synthetic_only: true
source_paths:
- backend/app/database.py
- tenant_service/app.py
- bff_service/app.py
- backend/app/orchestrator.py
- backend/app/mock_executor.py
- backend/app/reports.py
- backend/app/runtime.py
- docs/adr/0001-production-persistence.md
- backend/app/main.py
---

# Digital Withdrawal Data, Persistence and Audit Model

## Withdrawal database

The current application uses SQLite/WAL for the local/AVD baseline.

### `withdrawal_cases`
Key fields:

- id
- tenant_id
- member_ref
- product
- amount
- currency
- stage
- risk
- destination_suffix
- evidence_json
- created_at / updated_at

### `workflows`
Key fields:

- id
- query
- workload
- status
- result_json
- created_at / updated_at
- tenant_id
- user_id

`result_json` contains the detailed business workflow state, including agent traces, agent state, evidence, consent, decisions, mock execution and reports.

### `approvals`
Key fields:

- id
- workflow_id
- action
- resource
- risk
- status
- rationale
- requested_at
- decided_at
- decided_by
- decision_note
- tenant_id

### `documents`
- document identity;
- filename/title;
- collection;
- content type and size;
- created time;
- tenant ID.

### `chunks`
- document ID;
- chunk index/content;
- persisted vector;
- metadata JSON;
- tenant ID.

### `mock_executions`
Stores one execution per tenant/approval with:

- provider;
- action type;
- before/after JSON;
- validation JSON;
- requested by;
- timing;
- tenant ID.

### `audit_events`
Stores:

- event type;
- actor;
- entity;
- payload;
- tenant;
- previous hash;
- event hash.

The application computes a tenant-specific SHA-256 hash chain.

## Tenant identity database

### `tenants`
Synthetic tenant registration.

### `users`
User identity, tenant, role and account status.

### `member_profiles`
Synthetic member/account facts used by the Member journey:

- member_ref;
- masked account number;
- account type;
- total funds;
- currency;
- age/preservation age;
- condition-of-release;
- identity assurance;
- tax completeness;
- bank verification;
- restricted holding;
- recent profile change.

### `refresh_tokens`
Hashed refresh token records with revocation status.

### `revoked_access`
Revoked JWT `jti` values.

## BFF session database

`session` payloads contain server-side access/refresh token state and identity context. Browser code receives an opaque HttpOnly session cookie.

## Persistence controls

- WAL mode;
- 10-second SQLite busy timeout;
- tenant ID on business/evidence/audit records;
- short transactions;
- unique `(tenant_id, approval_id)` mock execution;
- tenant-filtered list/lookups/mutations;
- member-level filters for own workflows and case evidence.

## Audit and trace model

Application audit examples include:

- withdrawal reasoning completed;
- member consent acknowledged;
- approval decided;
- document previewed;
- document submitted / request fulfilled;
- mock execution completed;
- report generated;
- processing failure.

Agent traces persist inside workflow JSON with evidence references and handoff lineage.

## Reporting

Completion reports are deterministic masked Markdown built from persisted facts:

- workflow status;
- policy route;
- risk;
- human decision;
- execution mode;
- real payment calls;
- masked case;
- per-agent trace;
- evidence count.

## Production boundary

SQLite and local sessions are explicit prototype/sandbox choices. Production requires managed persistence, migration tooling, backup/recovery, stronger database-enforced tenant controls and shared session infrastructure.
