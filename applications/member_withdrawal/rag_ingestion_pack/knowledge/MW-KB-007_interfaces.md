# HTTP controller contracts and error semantics

**Document ID:** MW-KB-007
**Reference status:** Synthetic reference baseline
**Application ID:** MWCMS_REF
**Knowledge category:** api_contracts

## Purpose and scope
Illustrative application routes: POST /cases creates draft; GET /cases/{id}; PATCH /cases/{id} updates draft; PUT /cases/{id}/beneficiaries saves draft nomination; POST /cases/{id}/submit; POST /cases/{id}/documents; GET /review/queue; POST /review/{id}/decision; GET /cases/{id}/history. Session-derived actor/tenant, role gates, CSRF and idempotency apply. Validation 422, stale version 409, forbidden 403, case not found 404, unsupported media 415, too large 413. These are proposed contracts, not deployed APIs.

## Constraints and interpretation
- This is a curated, synthetic reference specification, not a representation of a deployed product.
- Open business decisions must not be treated as confirmed rules.
- An authorised person and tenant must be derived from the authenticated server-side session.

## Evidence and lineage
Reference-system specification, v1.0. Business change requirements are transcribed in technology-neutral form from supplied workshop inputs; architecture and physical design are proposed reference choices.
