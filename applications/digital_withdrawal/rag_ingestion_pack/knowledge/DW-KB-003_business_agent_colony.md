---
document_id: DW-KB-003
application_id: DIGITAL_WITHDRAWAL
application_version: release-baseline-2026-09-26
rag_scope_id: digital_withdrawal
title: Digital Withdrawal 16-Agent Business Colony
knowledge_category: business_agents
canonicality: curated
consumer_agents:
- SDLC-01
- SDLC-02
- SDLC-03
- SDLC-04
sensitivity: synthetic_or_masked
synthetic_only: true
source_paths:
- backend/app/agents.py
- backend/app/orchestrator.py
- DEVELOPER-GUIDE.md
- DEMO_TEST_CASES.md
- TEST-REPORT-2026-09-16.md
- artifacts/Digital_Withdrawal_Solution_Design.docx
---

# Digital Withdrawal 16-Agent Business Colony

## Registry

| ID | Name | Declared responsibility | Mode | Risk |
|---|---|---|---|---|
| AG-00 | Journey Orchestrator | Coordinate shared state, handoffs and control gates | READ | L2 |
| AG-01 | Intake and Case Agent | Validate input and duplicate-case signals | READ | L2 |
| AG-02 | Eligibility and Rules Agent | Evaluate preservation age and condition-of-release rules | READ | L2 |
| AG-03 | Identity and Assurance Agent | Evaluate identity assurance and step-up needs | READ | L2 |
| AG-04 | Tax Detail Agent | Validate tax-detail completeness without exposing values | BOUNDED WRITE | L2 |
| AG-05 | Bank Validation Agent | Verify destination-account ownership token | BOUNDED WRITE | L3 |
| AG-06 | Balance and Holdings Agent | Validate amount and restricted-holding constraints | READ | L2 |
| AG-07 | Effective Date Agent | Apply business-day and cutoff controls | READ | L2 |
| AG-08 | Risk Signal Agent | Combine protected risk indicators into a reason category | READ | L3 |
| AG-09 | Decision and Policy Agent | Compute allow, decline or human-review routing | READ | L3 |
| AG-10 | Human Review Agent | Prepare the evidence bundle for a named decision | BOUNDED WRITE | L3 |
| AG-11 | Transaction Orchestration Agent | Hold or invoke the approved mock withdrawal rail | TRANSACTION | L3 |
| AG-12 | Completion Verification Agent | Reconcile simulated completion state | READ | L2 |
| AG-13 | Communication Agent | Prepare an approved outcome communication | BOUNDED WRITE | L2 |
| AG-14 | Evidence and Audit Agent | Package reasoning, handoffs and evidence references | BOUNDED WRITE | L3 |
| AG-15 | Factory Validation Agent | Validate agent contracts, evidence use and gate state | READ | L2 |

## Runtime contract

Each agent result persists:

- `agent_id`;
- name;
- status;
- user-visible summary;
- deterministic summary;
- reasoning;
- reasoning mode;
- handoff source;
- evidence references;
- input keys;
- structured output;
- started/completed timestamps.

## Evidence scoping

The application does not indiscriminately give every retrieved document to every specialist.

Each specialist has a domain term set. Evidence is ranked for the specialist and document reuse is capped across agents. Examples:

- AG-02 — eligibility, preservation, condition-of-release;
- AG-03 — identity, assurance, authentication;
- AG-04 — tax / withholding;
- AG-05 — destination-account ownership;
- AG-06 — eligible balance / restricted holdings;
- AG-08 — risk / fraud / profile change / duplicate;
- AG-09 — policy route / decision gate;
- AG-10 — human review / approval authority;
- AG-11 — mock rail / execution gate / idempotency;
- AG-14 — audit chain / evidence lineage.

## LLM relationship

Each business specialist can perform one LLM-enriched reasoning turn, but:

- deterministic business controls execute first;
- the LLM receives a masked subset of case/state data;
- it must explain, not alter, the deterministic result;
- unsafe or contradictory text is discarded;
- provider failure falls back deterministically.

## Hard-stop invariants

- Failed AG-02 skips AG-03..AG-08.
- Hard-stop AG-09 skips AG-10..AG-13.
- Skipped agents remain visibly skipped; they are not represented as completed.
- AG-14/AG-15 preserve trace and control validation after hard stops.
