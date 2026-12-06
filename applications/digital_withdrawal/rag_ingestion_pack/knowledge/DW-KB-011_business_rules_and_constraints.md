---
document_id: DW-KB-011
application_id: DIGITAL_WITHDRAWAL
application_version: release-baseline-2026-09-26
rag_scope_id: digital_withdrawal
title: Digital Withdrawal Business Rules, Controls and Constraints
knowledge_category: business_rules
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
- backend/app/models.py
- backend/app/orchestrator.py
- backend/app/main.py
- backend/seed/digital_withdrawal_knowledge.md
- backend/app/mock_executor.py
- TEST-REPORT-2026-09-16.md
- FUNCTIONAL-REMEDIATION-2026-09-26.md
curation_notes: Prototype deterministic rules extracted from executable code. These
  are synthetic demonstration rules, not production policy.
---

# Digital Withdrawal Business Rules, Controls and Constraints

## Important status

These rules describe the **implemented synthetic prototype**. They are useful current-state evidence for impact analysis, but they are not authoritative production retirement/superannuation policy.

## Input constraints

### Withdrawal
- amount > 0 and <= 5,000,000;
- member age 18..100;
- preservation age 50..75;
- identity assurance level 0..3;
- supported account products: Retirement account / Pension account;
- supported currencies: AUD / USD / GBP / EUR.

## Eligibility rule

AG-02 passes only when:

`member_age >= preservation_age AND condition_of_release == true`

Otherwise eligibility hard-stops the case.

## Identity rule

Identity passes at assurance level >= 2. Lower levels require step-up / exception treatment.

## Tax rule

Tax details must be marked complete for normal progression. Incomplete tax details drive `request_information`, not automatic execution.

## Destination rule

Destination ownership must be verified. Unverified bank ownership contributes to protected review routing.

## Balance / holdings rule

A restricted holding prevents the normal full-withdrawal path and drives an information/exception condition. Eligible amount is set to zero when holdings are not clear.

## Effective-date rule

The prototype records `NEXT-BUSINESS-DAY` as the effective-date rule.

## Protected risk factors

Synthetic protected risk categories can include:

- recent profile change;
- duplicate request;
- high value (prototype threshold: >= 250,000);
- identity step-up;
- unverified bank.

Risk:
- High: 3 or more active categories;
- Medium: 1 or 2;
- Low: none.

The UI/LLM should expose category/reasoning rather than protected internal detection details.

## Policy route

AG-09:

- hard stop -> `declined`;
- tax incomplete or restricted holding -> `request_information`;
- other non-hard-stop exception/risk -> `human_review`;
- otherwise -> `straight_through`.

## Member consent

Member consent acknowledgement is required before approval. Consent is hashed against workflow ID, amount, currency and destination suffix.

## Human decision

For a pending approval:

- `approved`;
- `rejected`;
- `modified` -> documents requested.

Decision identity is authenticated; requester cannot approve self.

## Evidence request

When documents are requested:

- workflow becomes `documents_requested`;
- only originating member can upload to the case collection;
- successful upload restores pending review.

## Mock execution

- only approved decision;
- tenant must match;
- one mock execution per approval;
- no provider/payment SDK;
- zero real payment calls;
- successful simulation may debit the synthetic member balance in Tenant service;
- forced failure is a test-only path and produces rollback state.

## Safety constraints

- deterministic controls remain authoritative over LLM text;
- unsafe/contradictory LLM output falls back;
- prompt injection patterns rejected;
- case/member data masked/minimized;
- production adapters are absent.
