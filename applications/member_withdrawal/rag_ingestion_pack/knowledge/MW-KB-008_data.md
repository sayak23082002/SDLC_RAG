# Relational persistence and immutable submission snapshot

**Document ID:** MW-KB-008
**Reference status:** Synthetic reference baseline
**Application ID:** MWCMS_REF
**Knowledge category:** data_model

## Purpose and scope
Relational entities: Tenant, Member, Account, WithdrawalCase(case state, version), BeneficiaryNomination(case, ordinal, name, relationship, allocation), CaseReason, EvidenceDocument(category, checksum, object pointer), ApprovalDecision, AuditEvent, MockFulfilment. Database transactions atomically persist mutations and corresponding audit events. Maintain tenant-keyed queries, foreign keys and indexes; preserve immutable submitted snapshots. 100% total is cross-row submission-time service validation. Percentage precision remains open; DECIMAL(5,2) is illustrative only.

## Constraints and interpretation
- This is a curated, synthetic reference specification, not a representation of a deployed product.
- Open business decisions must not be treated as confirmed rules.
- An authorised person and tenant must be derived from the authenticated server-side session.

## Evidence and lineage
Reference-system specification, v1.0. Business change requirements are transcribed in technology-neutral form from supplied workshop inputs; architecture and physical design are proposed reference choices.
