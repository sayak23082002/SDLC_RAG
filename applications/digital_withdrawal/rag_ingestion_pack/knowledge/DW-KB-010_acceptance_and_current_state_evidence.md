---
document_id: DW-KB-010
application_id: DIGITAL_WITHDRAWAL
application_version: release-baseline-2026-09-26
rag_scope_id: digital_withdrawal
title: Digital Withdrawal Current-State Acceptance and Verification Evidence
knowledge_category: acceptance_evidence
canonicality: supporting_curated
consumer_agents:
- SDLC-01
- SDLC-02
- SDLC-03
- SDLC-04
- SDLC-05
sensitivity: synthetic_or_masked
synthetic_only: true
source_paths:
- RELEASE-AUDIT-2026-09-26.md
- DEMO_TEST_CASES.md
- TEST-REPORT-2026-09-16.md
- CUSTOMER-MANUAL-ACCEPTANCE-TESTS.md
- CODE-REVIEW.md
- DEFECT-REMEDIATION.md
- REMEDIATION-2026-09-24.md
- FUNCTIONAL-REMEDIATION-2026-09-25.md
- FUNCTIONAL-REMEDIATION-2026-09-26.md
curation_notes: Only business-application verification evidence is summarized. SDLC-specific
  test cases from mixed documents are excluded.
---

# Digital Withdrawal Current-State Acceptance and Verification Evidence

## Release baseline

The 26 September 2026 release audit records:

- **53 automated tests passed**;
- production frontend build passed;
- **24 cold-start deployed smoke tests passed, 0 failed**;
- administrator browser surface audit completed without request or console errors;
- member browser journey verified consent, streamed progress, human-review result, evidence action and user-scoped audit evidence;
- responsive audit at 488px showed no horizontal document overflow.

## Core business acceptance scenarios

### Authentication
Expected:
- HttpOnly BFF session;
- no browser JWT JSON exposure.

### Business-agent registry
Expected:
- 16 withdrawal business agents loaded from backend.

### New withdrawal request
Expected:
- tenant-scoped case and approval/workflow persisted.

### Tenant/member isolation
Expected:
- no cross-tenant cases/approvals/workflows/evidence;
- Member sees only own records/private evidence.

### Human decision
Expected:
- authenticated token identity is persisted as decision maker;
- self-approval is blocked.

### Evidence
Expected:
- owner/admin can add governed evidence;
- Member evidence is limited to owned case;
- requested evidence returns workflow to review.

### Prompt-injection control
Expected:
- known override patterns rejected before LLM call.

### Provider outage
Expected:
- bounded retry ends in deterministic fallback.

### Mock execution
Expected:
- execution only after approval;
- duplicate execution rejected;
- zero real payment calls;
- completion report exists.

### Knowledge routing
Expected:
- question such as “What is the withdrawal process?” returns governed retrieval and creates no case/approval.

### Hard stop
Expected:
- failed eligibility skips unnecessary specialists;
- declined route has no approval/execution opportunity;
- terminal masked report remains available.

### Observability
Expected:
- request ID correlates BFF/API activity;
- logs avoid API keys, JWTs, passwords and full sensitive payloads.

## Manual acceptance evidence for the withdrawal journey

The customer manual acceptance pack includes business tests for:

- tracing the 16-agent/evidence journey;
- HITL -> mock execution -> completion report;
- hard-stop containment.

## Production-readiness position

The code review states that the repository is suitable for local development, controlled demonstration, architecture review and adapter prototyping after automated gates pass, but remains unapproved for production financial processing.

## Evidence usage boundary

This document is supporting evidence for current implemented behavior, non-functional constraints, regression expectations and acceptance criteria. It should not be treated as the source of business policy where executable code or the current SDD disagrees.
