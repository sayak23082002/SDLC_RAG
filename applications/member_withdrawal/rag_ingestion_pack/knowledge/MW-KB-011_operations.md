# Nonfunctional and deployment reference boundaries

**Document ID:** MW-KB-011
**Reference status:** Synthetic reference baseline
**Application ID:** MWCMS_REF
**Knowledge category:** nonfunctional

## Purpose and scope
Sandbox targets proposed for confirmation: p95 page read <2s, submission <4s under synthetic load; 99.5% sandbox availability, RPO 24h and RTO 4h. These are not tested claims. Backups, restore exercise, connection pooling, database migration, structured correlation IDs, secure secrets and operational alerts required. Use synthetic records, no bank transfers, no deployed-system proof implied.

## Constraints and interpretation
- This is a curated, synthetic reference specification, not a representation of a deployed product.
- Open business decisions must not be treated as confirmed rules.
- An authorised person and tenant must be derived from the authenticated server-side session.

## Evidence and lineage
Reference-system specification, v1.0. Business change requirements are transcribed in technology-neutral form from supplied workshop inputs; architecture and physical design are proposed reference choices.
