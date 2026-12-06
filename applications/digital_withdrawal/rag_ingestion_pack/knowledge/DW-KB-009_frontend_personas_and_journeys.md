---
document_id: DW-KB-009
application_id: DIGITAL_WITHDRAWAL
application_version: release-baseline-2026-09-26
rag_scope_id: digital_withdrawal
title: Digital Withdrawal Frontend Personas and User Journeys
knowledge_category: frontend_ux
canonicality: curated
consumer_agents:
- SDLC-01
- SDLC-02
- SDLC-03
- SDLC-05
sensitivity: synthetic_or_masked
synthetic_only: true
source_paths:
- frontend/src/main.jsx
- frontend/src/gateway.js
- bff_service/app.py
- backend/app/main.py
- tenant_service/app.py
- docs/functional-flow.puml
- FUNCTIONAL-REMEDIATION-2026-09-25.md
- FUNCTIONAL-REMEDIATION-2026-09-26.md
- RELEASE-AUDIT-2026-09-26.md
---

# Digital Withdrawal Frontend Personas and User Journeys

## Login / onboarding

The UI presents synthetic personas:

- Member — submit and track requests;
- Administrator — review and govern;
- Approver — decide requests.

It also supports synthetic sandbox tenant registration for owner/admin creation and knowledge bootstrap.

## Member Operations journey

The current Member Operations UI:

1. displays the linked synthetic account summary;
2. asks the member for the withdrawal amount;
3. requires explicit sandbox consent;
4. submits the request;
5. shows live agent progress;
6. displays tenant/user-scoped requests;
7. shows stage, risk and outcome reason;
8. offers evidence submission when applicable.

The UI text explicitly states that identity, age, eligibility, tax, holdings and risk signals come from linked member/source-system context rather than being freely supplied by the Member.

## Live progress

The UI displays agent execution states and separates:

- actively running;
- waiting/gated/queued/ready;
- skipped/rolled-back/not-applicable;
- completed.

It renders a 16-card orchestration skeleton while the request is running.

## Grounded Q&A

The **Ask Cortex** / Grounded Q&A view:

- sends a knowledge question through the same authenticated BFF/WebSocket path;
- uses tenant evidence;
- shows reasoning mode;
- shows evidence count;
- does not create a withdrawal case for knowledge-only intent.

## Runtime colony

The colony view presents:

- AG-00..AG-15 registry;
- name/description;
- mode/risk;
- latest status;
- persisted run count;
- latest execution time.

## Evidence journey

The Evidence view provides:

- executed-agent trace;
- policy-skipped trace;
- handoffs;
- reasoning mode;
- evidence references;
- evidence-integrity status;
- document list;
- audit references;
- completion report;
- governed evidence upload.

If documents are requested, the Member receives a clear case-specific action and upload is linked to that workflow.

## Approver journey

The decision queue shows:

- workflow ID;
- member/product;
- amount/currency;
- masked destination;
- route and reason categories;
- risk;
- supporting evidence;
- review rationale.

Actions:

- Reject;
- Request documents;
- Approve;
- Run mock execution after approval.

## Administrator / owner journey

The governance view presents:

- registered business agents;
- tenant document/workflow counts;
- failed workflow count;
- mock completion count;
- real payment call count (always zero by design);
- runtime governance controls;
- latest trace diagnostics.
