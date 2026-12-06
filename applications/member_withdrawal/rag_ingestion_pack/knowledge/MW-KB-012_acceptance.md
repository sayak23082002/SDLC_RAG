# Functional, security and audit acceptance cases

**Document ID:** MW-KB-012
**Reference status:** Synthetic reference baseline
**Application ID:** MWCMS_REF
**Knowledge category:** acceptance

## Purpose and scope
Positive: no nominees; one at 100; two at 60/40; three at 20/30/50; each allowed withdrawal reason; Other with explanation; new upload with each category; assigned reviewer read-only visibility. Negative: four nominees; 99/101 total; missing/zero allocation; missing relationship; missing/invalid reason; Other lacking explanation; upload without category; tenant-crossing attempts; self-approval; direct API bypass; stale draft edit; post-submit nomination mutation. Check successful persisted changes create business audit; denied attempts do not appear as successful mutations.

## Constraints and interpretation
- This is a curated, synthetic reference specification, not a representation of a deployed product.
- Open business decisions must not be treated as confirmed rules.
- An authorised person and tenant must be derived from the authenticated server-side session.

## Evidence and lineage
Reference-system specification, v1.0. Business change requirements are transcribed in technology-neutral form from supplied workshop inputs; architecture and physical design are proposed reference choices.
