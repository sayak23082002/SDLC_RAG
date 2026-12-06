# Classical two-tier logical system architecture

**Document ID:** MW-KB-006
**Reference status:** Synthetic reference baseline
**Application ID:** MWCMS_REF
**Knowledge category:** solution_design

## Purpose and scope
Tier 1 comprises one Spring Boot MVC deployable unit containing server-rendered presentation endpoints, controllers, business services, deterministic validation, tenancy guards, reviewer workflow, upload and simulated fulfilment logic. Tier 2 is PostgreSQL 16 with ACID case/approval/audit tables. Browser accesses the application over HTTPS and never connects to SQL. Evidence bytes are private application-managed storage, with metadata in database. No separate business microservices, independent gateway, distributed orchestration or autonomous processing.

## Constraints and interpretation
- This is a curated, synthetic reference specification, not a representation of a deployed product.
- Open business decisions must not be treated as confirmed rules.
- An authorised person and tenant must be derived from the authenticated server-side session.

## Evidence and lineage
Reference-system specification, v1.0. Business change requirements are transcribed in technology-neutral form from supplied workshop inputs; architecture and physical design are proposed reference choices.
