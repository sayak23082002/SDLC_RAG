---
document_id: DW-KB-001
application_id: DIGITAL_WITHDRAWAL
application_version: release-baseline-2026-09-26
rag_scope_id: digital_withdrawal
title: Digital Withdrawal Business Context and Capabilities
knowledge_category: business_context
canonicality: curated
consumer_agents:
- SDLC-01
- SDLC-02
- SDLC-03
- SDLC-05
sensitivity: synthetic_or_masked
synthetic_only: true
source_paths:
- README.md
- backend/seed/digital_withdrawal_knowledge.md
- DEVELOPER-GUIDE.md
- artifacts/Digital_Withdrawal_Solution_Design.docx
- backend/app/orchestrator.py
- frontend/src/main.jsx
curation_notes: Curated from implemented application evidence. Aspirational 'resume'
  claims in older design material were not carried forward.
---

# Digital Withdrawal Business Context and Capabilities

## Purpose

Cortex Digital Withdrawal is a vendor-neutral reference application for a governed, agent-assisted **full-withdrawal** journey in retirement / superannuation scenarios. The reference build uses synthetic identities, account values and control outcomes.

The application is intended for architecture review, controlled demonstration, adapter prototyping and customer-sandbox evaluation. It is not approved for autonomous financial execution or production funds movement.

## Primary business outcome

Coordinate a full withdrawal request through:

1. validated intake;
2. eligibility and condition-of-release controls;
3. identity assurance;
4. tax-detail validation;
5. destination-account verification;
6. balance / restricted-holding assessment;
7. effective-date calculation;
8. protected risk routing;
9. deterministic policy decision;
10. human review when required;
11. mock-only execution;
12. completion, communication and audit.

## Implemented capabilities

- Withdrawal request intake and tenant-scoped case creation.
- Duplicate-request signal handling.
- Preservation-age and condition-of-release validation.
- Identity assurance and step-up determination.
- Tax-detail completeness checking.
- Destination-account ownership verification.
- Eligible balance and restricted-holding validation.
- Effective-date rule application.
- Protected-risk categorization.
- Deterministic decision routing.
- Human approval, rejection and request-for-information.
- Case-specific supporting evidence submission.
- Idempotent mock execution after approval.
- Completion reconciliation and masked reporting.
- Evidence-grounded Q&A without creating a workflow.
- Per-agent evidence/reasoning trace.
- Tenant- and member-scoped visibility.
- Hash-linked audit evidence.

## Business personas

### Member
Submits and tracks their own withdrawal, acknowledges sandbox consent, can answer evidence requests and can proactively add evidence to their own case.

### Administrator / owner
Reviews tenant-level application state, runtime colony, evidence and governance information.

### Approver
Receives the decision queue, reviews evidence and rationale, records approve/reject/request-documents decisions and can invoke mock execution after approval.

## Business boundary

- The bundled application performs **zero real payment calls**.
- Approval is a decision record, not funds movement.
- The supplied executor is a simulator.
- All identity/account information in the prototype is synthetic or masked.
- Live source/payment integrations are production extension points.
