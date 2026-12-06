---
document_id: DW-KB-002
application_id: DIGITAL_WITHDRAWAL
application_version: release-baseline-2026-09-26
rag_scope_id: digital_withdrawal
title: Digital Withdrawal Business Workflow and State Model
knowledge_category: business_workflow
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
- docs/business-agent-flow.puml
- docs/functional-flow.puml
- backend/app/orchestrator.py
- backend/app/agents.py
- backend/app/main.py
- backend/app/mock_executor.py
- FUNCTIONAL-REMEDIATION-2026-09-25.md
- FUNCTIONAL-REMEDIATION-2026-09-26.md
- TEST-REPORT-2026-09-16.md
---

# Digital Withdrawal Business Workflow and State Model

## End-to-end workflow

```text
Member authentication
  -> Withdrawal request + consent
  -> Evidence retrieval
  -> AG-00 Journey Orchestrator
  -> AG-01 Intake
  -> AG-02 Eligibility
       -> if failed: skip AG-03..AG-08
  -> AG-03 Identity
  -> AG-04 Tax
  -> AG-05 Bank
  -> AG-06 Balance / Holdings
  -> AG-07 Effective Date
  -> AG-08 Risk
  -> AG-09 Policy Route
       -> declined
       -> request_information
       -> human_review
       -> straight_through
  -> AG-10 Human Review when required
  -> Approved gate
  -> AG-11 Mock Transaction
  -> AG-12 Completion Verification
  -> AG-13 Communication
  -> AG-14 Evidence / Audit
  -> AG-15 Factory Validation
```

## Intent routing

The request router distinguishes:

- `conversation` — greeting/help;
- `knowledge` — retrieval-grounded explanation, no business workflow;
- `analysis` — explicit withdrawal action / assessment, creates a workflow.

## Case creation

For an action request, the orchestrator creates:

- case ID (`DW-...`);
- tenant ID;
- masked member reference;
- destination suffix;
- typed withdrawal facts;
- retrieved evidence;
- workflow and decision state.

If typed facts are omitted, the demo can generate a deterministic synthetic case from the request text. Member/viewer requests use protected account facts from the linked synthetic member profile and allow only the requested amount plus consent to vary in the UI.

## Deterministic policy routes

AG-09 uses upstream deterministic state:

- `declined` — eligibility hard stop;
- `request_information` — tax incomplete or restricted holding;
- `human_review` — non-hard-stop protected risk, insufficient identity assurance or unverified destination;
- `straight_through` — required deterministic checks pass.

## Hard-stop behavior

### Eligibility hard stop
If AG-02 is ineligible:

- AG-03 through AG-08 are recorded as `skipped`;
- no LLM call occurs for skipped specialists;
- AG-09 records `declined`;
- AG-10 through AG-13 are skipped;
- AG-14 and AG-15 retain trace/control validation responsibilities.

### Policy hard stop
If AG-09 marks `hard_stop`, approval and execution specialists do not run.

## Human-review / evidence cycle

For a reviewable case:

- approval record is tenant scoped;
- approver may `approved`, `rejected`, or `modified`;
- `modified` means documents are requested;
- workflow status becomes `documents_requested`;
- only the originating member can upload evidence to `case:<workflow_id>`;
- successful requested evidence returns the workflow to pending approval;
- approval cannot be granted without fact-bound member consent;
- requester self-approval is blocked.

## Execution continuation

After approval:

- mock execution checks tenant and approval status;
- execution is unique per tenant/approval;
- successful execution updates AG-11 through AG-14;
- completion report is generated;
- repeated execution is rejected;
- forced failure produces `mock_rolled_back`;
- real payment calls remain zero.

## State vocabulary

### Workflow / case states
- `declined`
- `documents_requested`
- `awaiting_approval`
- `ready_for_mock_execution`
- `approved`
- `rejected`
- `mock_succeeded`
- `mock_rolled_back`

### Agent execution states
- `running`
- `completed`
- `waiting`
- `gated`
- `queued`
- `ready`
- `skipped`
- `rolled_back`
- `not_applicable`

## Audit consequences

Important transitions write audit events for reasoning completion, consent, decisions, evidence submission/request fulfilment, mock execution and report generation.
