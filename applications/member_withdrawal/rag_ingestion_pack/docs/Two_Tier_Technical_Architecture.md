# Member Withdrawal Case Management System — Technical Architecture

**Document status:** Synthetic reference design | v1.0 | 18 November 2026

## 1. Architecture definition and scope

- Two-tier means Tier 1: a single deployable web/application runtime containing presentation endpoints, server-rendered or browser-served UI assets, deterministic service logic, validation, access controls and case workflow; Tier 2: a relational database containing transactional state and audit. The browser is a client endpoint and is not counted as an independent enterprise application tier.

- This is a logical reference blueprint. It does not claim production deployment. The application itself does not call external generative services or rely on autonomous decisioning.

## 2. Logical topology

| Tier / boundary | Responsibilities | Reference choices |
|---|---|---|
| Client browser | Forms, local feedback, session cookies | HTML/CSS/vanilla JS or server-rendered templates |
| Tier 1: Web/application server | UI delivery, controllers, business rules, role guards, workflow, document upload handler, logging | Java 21 + Spring Boot MVC in one deployable runtime; server-side HTML templates |
| Tier 2: Relational data store | ACID records, views, constraints, persistence audit | PostgreSQL 16 reference; managed in production |
| Controlled evidence file area | Encrypted storage for uploaded binary files | Application-managed filesystem/volume; storage dependency, not business service tier |

- A reverse proxy/load balancer is optional infrastructure at the perimeter, not an extra business-processing tier. A separate identity service, gateway or distributed service mesh is not required by the reference logical architecture.

## 3. Request and transaction pathways

- Create draft: browser → application session guard → case controller → case service → SQL transaction → database → response.

- Submit: browser → controller → server-side reason/nomination validation → case state guard → ownership/tenant checks → transactional state update and snapshot → audit row → commit.

- Upload: browser → size/MIME/extension checks → malware scanning hook → content checksum and private file storage → metadata transaction → audit event. Roll back metadata on failure; reconcile orphaned files via maintenance job.

- Approval: assigned reviewer opens a read-only submitted snapshot → policy guard enforces reviewer assignment and no-self-approval → transactional approval event → eligible simulated fulfilment.

## 4. Application components

| Component | Responsibility | Key contract |
|---|---|---|
| Session & RBAC filter | Server-side auth and role/tenant context | Reject missing/foreign scope |
| CaseController / CaseService | Draft, submit, status, versioning | State/version gate |
| NominationValidator | Count, completeness, share total, immutability | Exact decimal arithmetic |
| ReasonValidator | Allowed value and Other explanation | Server-side 422 |
| EvidenceService | Upload/category restrictions and metadata | File-safety and case ownership |
| ReviewService | Queue and decisions | Assignment/four-eyes |
| RuleEngine | Deterministic account/eligibility checks | Versioned rule tables |
| AuditRepository | Append-only history and request correlation | No mutation events for denied writes |
| MockExecutionService | Deterministic post-gate simulated outcome | Idempotency key |

## 5. Database schema and constraints

- Core relational schema: tenants, members, accounts, cases, beneficiary_nominations, case_reason, evidence_documents, approval_decisions, case_events, audit_events and mock_executions.

- Create composite (tenant_id, case_id) indexes for access paths, unique active idempotency keys for create/fulfilment, foreign key integrity, case version for optimistic concurrency, stable immutable submission_snapshot JSON or normalised version table.

- A 100% cross-row total is enforced transactionally by the application on submission, not by an invalid row-level SQL CHECK. Count and per-row bounds validated on write and revalidated on submit.

## 6. Security and compliance boundary

- Authenticated server-side session cookie must be HttpOnly, Secure and SameSite constrained; anti-CSRF token is required on changes. Session establishment binds member, tenant and roles; changes cannot trust client-provided identity.

- Review assignment and no-self-approval are checked server-side. Evidence downloads use authorised streaming, never public file URLs. Encrypt backups and stored evidence; limit PII in logs.

- Audit trail is append-only at application and database permissions; detect unauthorised updates and establish external retention controls before production.

## 7. Deployment and operations

- Illustrative deployment: browser clients → TLS ingress → one or more stateless web/application instances → PostgreSQL; private evidence volume is attached or accessed through approved protected storage. Scaling web replicas does not change logical tier count.

- Health probes, connection pooling, migrations, automated backup, restore test, structured diagnostic correlation, secure configuration and controlled release rollback are expected.

- Do not claim the illustrative performance and availability targets are validated before measurement.

## 8. Change impact by scenario

| Scenario | Application components | Schema/data effect |
|---|---|---|
| Beneficiary nomination | Draft UI, NominationValidator, submit snapshot, reviewer view | BeneficiaryNomination and audit rows |
| Withdrawal reason | Reason dropdown and conditional explanation, ReasonValidator | CaseReason and submission snapshot |
| Document category | Upload form, EvidenceService, reviewer metadata view | EvidenceDocument category_code and audit |

## 9. Failure handling and design test points

- Expected failures: invalid totals (422), foreign tenant (404/403 per disclosure policy), stale update (409), unsupported category (422), duplicate submit (idempotent or 409), forbidden reviewer action (403), invalid upload type/size (415/413).

- Atomicity tests must prove there is no partial state update without corresponding audit and version increment. Evidence storage reconciliation must handle interrupted file operations.

## 10. Architecture decisions and unresolved items

- Reference design decisions: single application deployable; PostgreSQL; server-rendered pages; strict database access from server only; no direct browser-to-database access; no real payments.

- Pending business decisions from the system handbook remain open; the illustration of DECIMAL(5,2) is not an authorised percentage-precision rule.
