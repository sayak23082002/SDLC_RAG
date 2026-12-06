# Case workflow and state controls

**Document ID:** MW-KB-002
**Reference status:** Synthetic reference baseline
**Application ID:** MWCMS_REF
**Knowledge category:** business_workflow

## Purpose and scope
The allowed state progression is Draft > Submitted > Validating > Awaiting Documents / Awaiting Approval / Rejected / Ready for Fulfilment > Simulated Fulfilment > Reconciled > Completed. Document response routes back for validation or review. Every transition checks actor, tenant, ownership, current state and case version. Submit freezes a read-only snapshot of customer input. No modifications to submitted nomination values are permitted in this change scope.

## Constraints and interpretation
- This is a curated, synthetic reference specification, not a representation of a deployed product.
- Open business decisions must not be treated as confirmed rules.
- An authorised person and tenant must be derived from the authenticated server-side session.

## Evidence and lineage
Reference-system specification, v1.0. Business change requirements are transcribed in technology-neutral form from supplied workshop inputs; architecture and physical design are proposed reference choices.
