# Member and reviewer interface behaviour

**Document ID:** MW-KB-010
**Reference status:** Synthetic reference baseline
**Application ID:** MWCMS_REF
**Knowledge category:** frontend_journeys

## Purpose and scope
Member pages: case list, create draft, case details, optional nominee editor with immediate count/share feedback, reason dropdown and conditional Other field, evidence-upload page with mandatory category selector, submit and status history. Reviewer pages: assigned worklist, evidence and reason metadata, read-only nomination snapshot, decision action with no-self-approval guard. UI feedback is advisory; all security and validation run server-side. Labels, error associations and keyboard navigation are required.

## Constraints and interpretation
- This is a curated, synthetic reference specification, not a representation of a deployed product.
- Open business decisions must not be treated as confirmed rules.
- An authorised person and tenant must be derived from the authenticated server-side session.

## Evidence and lineage
Reference-system specification, v1.0. Business change requirements are transcribed in technology-neutral form from supplied workshop inputs; architecture and physical design are proposed reference choices.
