# Deterministic simulated fulfilment and reconciliation

**Document ID:** MW-KB-013
**Reference status:** Synthetic reference baseline
**Application ID:** MWCMS_REF
**Knowledge category:** operations

## Purpose and scope
After deterministic eligibility checks and necessary human approval, a mock fulfilment record is created with a unique idempotency key, status and reconciliation correlation. No live payout, bank API, beneficiary distribution or monetary settlement occurs. Nomination and reason metadata are informational only; document category does not establish evidence validity. Reconciliation verifies simulated records and moves case to completed.

## Constraints and interpretation
- This is a curated, synthetic reference specification, not a representation of a deployed product.
- Open business decisions must not be treated as confirmed rules.
- An authorised person and tenant must be derived from the authenticated server-side session.

## Evidence and lineage
Reference-system specification, v1.0. Business change requirements are transcribed in technology-neutral form from supplied workshop inputs; architecture and physical design are proposed reference choices.
