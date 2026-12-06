# Member Withdrawal Case Management System — System Handbook

**Document status:** Synthetic reference design | v1.0 | 18 November 2026

## 1. Purpose, status and design boundary

- This specification defines a standalone, classical, deterministic business application for managing member full-withdrawal cases in a multi-tenant retirement-benefits sandbox. It is an internally consistent target reference design, not a claim that a deployed system exists.

- Reference baseline is intentionally narrow: the system supports member intake, draft management, rule-based validations, manual review, evidence collection, simulated fulfilment, reconciliation, notifications and audit. No real funds are moved.

- The change scenarios in this handbook are proposed enhancements to that reference baseline. A change being specified does not imply that it already exists. All member, tenant, account, case and document values are synthetic.

- In scope: authenticated member and approver journeys, case processing, reference data, deterministic case rules, evidence and audit. Excluded: actual banking integrations, live identity verification, legal nomination adjudication, real payment and production assurance claims.

## 2. Business operating model and capabilities

| Capability | Baseline behaviour | Boundary |
|---|---|---|
| Member access | Authenticated tenant-scoped membership and account ownership | No cross-tenant access |
| Withdrawal case intake | Create draft, edit eligible fields, submit a full-withdrawal request | One case per request; duplicate protection |
| Eligibility checks | Rule-driven release eligibility and account status | Never inferred from free text |
| Evidence handling | Upload controlled file formats; maintain metadata; reviewer may request further evidence | Category is a proposed enhancement |
| Human approval | Route exception cases to designated approver; approve/reject/request documents | Requester cannot approve own case |
| Fulfilment | Simulated execution after required checks and approvals | Zero real-money transfers |
| Audit/reconciliation | Record immutable-append audit history and simulated execution comparison | Operational access governed |

- Representative roles: member (owns case), authorised member-operations officer (assists with permitted delegated actions), approver (reviews assigned cases), application administrator (system and reference-data operations; no automatic nomination-edit privilege), auditor (read-only governed inspection).

- Tenant identity is always derived from authenticated session context; browser-supplied tenant IDs do not establish authority.

## 3. Lifecycle and workflow state machine

- Draft → Submitted → Validating → [Awaiting Documents | Awaiting Approval | Rejected | Ready for Fulfilment] → Simulated Fulfilment → Reconciled → Completed. Evidence resubmission returns a case to validation or review. All transitions require role, case version and allowed-state checks.

- For this reference design, an approver decision is required when deterministic policy marks manual review. A valid fully automated route may proceed to simulated fulfilment if no manual-review reason applies.

| State | Allowed actor/action | Guard |
|---|---|---|
| Draft | Member creates/updates/discards | Owner and same tenant |
| Submitted | System accepts completed request | Mandatory fields and server validation |
| Awaiting Documents | Member uploads requested evidence | Case open and upload permission |
| Awaiting Approval | Assigned approver inspects/decides | No self-approval |
| Ready for Fulfilment | System schedules mock fulfilment | Approved or policy-cleared |
| Completed | Read-only case history | Reconciled mock result |

- Concurrent updates use optimistic versioning. Successful submission captures a versioned, read-only snapshot of submitted fields. Changes after submission are rejected unless a separately authorised future change explicitly enables them.

## 4. Change scenario A — optional beneficiary nomination

- Business purpose: let a member record informational nominee instructions against a withdrawal request without changing eligibility, approval authority or simulated fund handling.

- Requirement A1: nomination is optional. An absent nomination does not block submission.

- Requirement A2: if chosen, capture one to three beneficiaries; each needs full name, relationship and allocation percentage. Entries cannot be partial.

- Requirement A3: each share must be greater than zero and at most 100%; totals must equal exactly 100%; 99% and 101% are rejected. The server independently validates irrespective of browser checks.

- Requirement A4: while draft, an entitled member can add/edit/delete entries. Removing the final entry returns the case to no-nomination state.

- Requirement A5: on submission, persist the confirmed nomination snapshot; approver can view it read-only only for assigned cases. No post-submission modification is assumed.

- Requirement A6: successful persisted additions/edits/deletions produce tenant-scoped audit events; denied attempts are captured as denied security events, not successful mutations. A delegated operations officer may act only when separately authorised.

- Requirement A7: no beneficiary payout, beneficiary verification, legal nomination adjudication or change to decision outcomes.

- Acceptance examples: valid none / [100] / [60,40] / [20,30,50]; invalid four entries, [60,39], <=0%, missing relationship and foreign-tenant case.

- Open decisions: allocation decimal precision; draft persistence/audit boundary; masked final-report inclusion; additional data retention and masking. These must be resolved before release.

## 5. Change scenario B — mandatory withdrawal reason

- Every new submitted withdrawal request requires one reason from Retirement, Financial Hardship, Permanent Departure, Other. These are labels, not eligibility classifications.

- Other requires nonblank explanation. Missing/unknown reasons or Other with no explanation fail server-side validation. Store selected reason with case and show it read-only to authorised reviewer.

- No retrospective classification, change to eligibility or payment integrations. Open decisions: explanation maximum length and whether to include it in masked completion reports.

## 6. Change scenario C — supporting-document category

- Every newly uploaded document requires exactly one member-selected category: Identity, Tax, Bank Account, Other. Reject missing/unknown category at the server boundary.

- Store category with file metadata and case/tenant ownership; show read-only beside metadata to authorised approver. Applies to proactive and reviewer-requested uploads.

- Category is descriptive only: it does not verify document contents, alter acceptance or routing, or change existing upload safety rules. Existing documents remain unclassified unless explicitly migrated.

- Open decisions: can an approver correct the selected category; should the masked completion report include it.

## 7. Data model and ownership

| Entity | Important attributes | Integrity rules |
|---|---|---|
| Tenant | tenant_id, status | Isolation root |
| Member | member_id, tenant_id, principal_ref | Belongs to one tenant |
| WithdrawalCase | case_id, tenant_id, member_id, account_id, state, version, submitted_at | Account ownership and state checks |
| BeneficiaryNomination | nomination_id, case_id, ordinal, full_name, relationship, allocation_pct | Draft-only modification; max three; submission total 100 |
| CaseReason | case_id, reason_code, other_explanation | Mandatory for new submission |
| EvidenceDocument | document_id, case_id, tenant_id, category_code, object_key, checksum, upload_state | Category required for new upload |
| ApprovalDecision | decision_id, case_id, approver_id, decision, timestamp | Four-eyes rule |
| AuditEvent | event_id, tenant_id, actor_id, case_id, event_type, before_hash, after_hash, recorded_at | Append-only and traceable |
| MockFulfilment | execution_id, case_id, idempotency_key, result | No real payment connector |

- Use explicit tenant_id on owned entities or ownership enforced through foreign key joins and tenant-scoped queries; foreign keys alone do not replace row-level authorisation.

- Reference design chooses DECIMAL(5,2) for percentage storage only as an illustrative physical type. Actual permitted precision remains a business decision. Never assume a rounding tolerance without approval.

- Documents contain metadata and opaque storage references; uploaded bytes should be stored in a controlled file volume/object repository, not in audit logs.

## 8. Roles, access, privacy and audit

- Member: create and update own draft, submit, upload evidence for own open case, inspect status. Approver: read assigned submitted case, evidence and snapshots; record review decision, never edit member nomination.

- Operations officer: delegated assisted service only where explicitly granted and audited. Administrator: reference-data/support rights do not imply business approval or beneficiary editing. Auditor: least-privilege read access to authorised audit views.

- Use server-managed authenticated sessions, anti-CSRF tokens for mutations, HTTPS/TLS on access paths, password or enterprise identity policy, parameterised SQL and allowlisted file types/sizes; check authorisation on every write and read.

- Successful mutations emit append-only tenant-scoped audit events with actor, case, action, timestamp, correlation and version. Denied attempts are distinct security records. Define retention, legal hold and export controls before production.

## 9. Interfaces and deterministic business services

| Operation | Method/path (illustrative) | Core controls |
|---|---|---|
| Create case | POST /cases | Member + tenant scoping; idempotency |
| Read case | GET /cases/{id} | Owner or assigned reviewer |
| Update draft | PATCH /cases/{id} | Draft only; optimistic version |
| Save nominees | PUT /cases/{id}/beneficiaries | Draft + count/share rules |
| Submit | POST /cases/{id}/submit | Validate reason, nominees and eligibility |
| Upload document | POST /cases/{id}/documents | Validate category, MIME, file safety, ownership |
| List reviewer work | GET /review/queue | Assigned cases only |
| Decide | POST /review/{id}/decision | Assigned approver + four-eyes |
| Get audit | GET /cases/{id}/history | Auditor/authorised visibility |

- These routes are reference endpoint contracts, not assertions of an existing deployed API. For the strict two-tier model, HTTP handlers and all deterministic services reside within the application tier; no independent middleware or microservice tier is introduced.

- All writes run in atomic SQL transactions; controlled failures use clear 400/403/404/409/422 semantics and correlation IDs. Sensitive validation details are not leaked across tenants.

## 10. NFR and operational reference targets

- Illustrative design targets requiring confirmation: 95th-percentile basic page read under 2 seconds and transactional submission under 4 seconds at agreed synthetic load; 99.5% demonstration environment availability; restore point 24h and restore time 4h. These are planning targets, not achieved measurements.

- Implement accessibility-aware labelled fields, keyboard navigation, meaningful validation messaging, upload scanning, structured metrics, time-correlated logs, data backups and restore exercises.

- Security acceptance includes cross-tenant negative tests, direct-API bypass tests, concurrent submission tests, unauthorised approver tests and file-validation tests. Enforce separate dev/test data and secrets.

## 11. Decision register and non-assumptions

| ID | Decision / open issue | Status |
|---|---|---|
| D-01 | Nomination percentage precision and rounding | Open |
| D-02 | Post-submission nominee changes | Not in agreed scope |
| D-03 | Nomination masked-report inclusion | Open |
| D-04 | Draft persistence and audit scope | Open |
| D-05 | Beneficiary privacy retention and masking | Open |
| D-06 | Other explanation maximum length | Open |
| D-07 | Reason explanation in completion report | Open |
| D-08 | Reviewer correction of document category | Open |
| D-09 | Document category in completion report | Open |
| D-10 | Reference performance and resilience targets | Illustrative; confirm |

- Every unresolved decision remains explicitly open in design artefacts and must not be silently interpreted as approved behaviour.

## 12. Test and acceptance programme

- Functional: successful no-nominee submission; 1/2/3 nominees; invalid total and count; reason choices and Other; proactive and reviewer-requested evidence categories; reviewer read-only visibility.

- Security: cross-tenant case/document access denied; self-approval denied; role escalation denied; direct HTTP invalid payload rejected; unauthorised actions absent from successful mutation audit.

- Integrity: atomic transaction rollback on partial failure; duplicate idempotency; stale-version conflict; post-submit mutation blocked; snapshot stable; audit-to-entity reconciliation.

- Operational: synthetic load baseline, backup/restore, accessibility walkthrough and safe reporting with masked personal data.
