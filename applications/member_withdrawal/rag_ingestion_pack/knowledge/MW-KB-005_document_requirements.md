# Supporting document upload and category specification

**Document ID:** MW-KB-005
**Reference status:** Proposed enhancement
**Application ID:** MWCMS_REF
**Knowledge category:** evidence_workflow

## Purpose and scope
PROPOSED CHANGE: Every newly uploaded document must select one category Identity, Tax, Bank Account or Other. Backend rejects missing or unrecognised category. The value is member-supplied metadata, not proof of validity. Apply to proactive and reviewer-requested uploads. Persist against owning case and tenant; assigned reviewer sees alongside document metadata. Never retroactively classify existing files, change upload safety limits, or use automated file-content classification. Reviewer correction and masked-report inclusion remain open.

## Constraints and interpretation
- This is a curated, synthetic reference specification, not a representation of a deployed product.
- Open business decisions must not be treated as confirmed rules.
- An authorised person and tenant must be derived from the authenticated server-side session.

## Evidence and lineage
Reference-system specification, v1.0. Business change requirements are transcribed in technology-neutral form from supplied workshop inputs; architecture and physical design are proposed reference choices.
