# Withdrawal reason field specification

**Document ID:** MW-KB-004
**Reference status:** Proposed enhancement
**Application ID:** MWCMS_REF
**Knowledge category:** business_rules

## Purpose and scope
PROPOSED CHANGE: All new submissions must supply exactly one of Retirement, Financial Hardship, Permanent Departure, Other. Other requires nonblank explanation. Backend rejects missing/unrecognised option or missing explanation. Persist reason with case; show assigned reviewer read-only. Reason is descriptive and does not change eligibility or approval routing. Explanation maximum length and report inclusion remain open.

## Constraints and interpretation
- This is a curated, synthetic reference specification, not a representation of a deployed product.
- Open business decisions must not be treated as confirmed rules.
- An authorised person and tenant must be derived from the authenticated server-side session.

## Evidence and lineage
Reference-system specification, v1.0. Business change requirements are transcribed in technology-neutral form from supplied workshop inputs; architecture and physical design are proposed reference choices.
