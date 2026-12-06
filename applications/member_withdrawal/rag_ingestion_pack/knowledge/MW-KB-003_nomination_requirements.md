# Optional beneficiary nomination business specification

**Document ID:** MW-KB-003
**Reference status:** Proposed enhancement
**Application ID:** MWCMS_REF
**Knowledge category:** business_rules

## Purpose and scope
PROPOSED CHANGE: Nomination is optional, with zero or one-to-three beneficiaries. Each selected nominee has full name, relationship and percentage. Each percentage is >0 and <=100, and the sum must equal exactly 100 before submission. UI and server independently validate. Draft can add/edit/remove; deleting final nominee returns to no-nomination. On submit create read-only snapshot, visible to assigned approver. Nomination never initiates beneficiary payment, alters eligibility or permits legal adjudication. Valid: none, 100, 60+40, 20+30+50. Invalid: four nominees, 60+39, zero or negative, missing relationship. Decimal precision is open.

## Constraints and interpretation
- This is a curated, synthetic reference specification, not a representation of a deployed product.
- Open business decisions must not be treated as confirmed rules.
- An authorised person and tenant must be derived from the authenticated server-side session.

## Evidence and lineage
Reference-system specification, v1.0. Business change requirements are transcribed in technology-neutral form from supplied workshop inputs; architecture and physical design are proposed reference choices.
