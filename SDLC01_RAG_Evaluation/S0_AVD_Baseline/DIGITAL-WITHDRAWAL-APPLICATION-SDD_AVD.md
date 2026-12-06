---
document_id: DW-SDD-001
application_id: DIGITAL_WITHDRAWAL
application_version: release-baseline-2026-09-26
rag_scope_id: digital_withdrawal
title: Digital Withdrawal Application SDD - Current-State Prototype Baseline
knowledge_category: solution_design
canonicality: canonical_curated
consumer_agents:
  - SDLC-01
  - SDLC-02
  - SDLC-03
  - SDLC-04
  - SDLC-05
sensitivity: synthetic_or_masked
synthetic_only: true
source_paths:
  - README.md
  - docs/CURRENT-TECHNICAL-BLUEPRINT.md
  - docs/architecture.puml
  - docs/business-agent-flow.puml
  - docs/functional-flow.puml
  - DEVELOPER-GUIDE.md
  - backend/app/agents.py
  - backend/app/orchestrator.py
  - backend/app/main.py
  - bff_service/app.py
  - tenant_service/app.py
  - backend/app/database.py
  - backend/app/rag.py
  - backend/app/security.py
  - backend/app/mock_executor.py
  - frontend/src/main.jsx
  - RELEASE-AUDIT-2026-09-26.md
curation_notes:
  Application-only current-state SDD. Legacy SDLC-framework implementation
  content in mixed source files was excluded.
---

# Digital Withdrawal Application SDD

## 1. Document purpose

This document is the canonical current-state System / Solution Design Description for the **Digital Withdrawal business application** used as the first reference application for the refactored Release-1 SDLC framework.

It intentionally describes the business application only. The legacy SDLC workflow that is co-located in the source repository is outside this application baseline and must not be treated as Digital Withdrawal application knowledge.

**Application:** Cortex Digital Withdrawal  
**Application ID:** `DIGITAL_WITHDRAWAL`  
**Baseline:** `release-baseline-2026-09-26`  
**RAG scope:** `digital_withdrawal`  
**Execution boundary:** prototype / local / AVD / controlled demonstration / customer sandbox with synthetic or masked data. No bundled code can move real funds.

## 2. Business purpose and scope

The application demonstrates a governed, tenant-aware digital full-withdrawal journey for retirement / superannuation scenarios. A request is assessed through deterministic business controls, evidence retrieval and a 16-agent business colony. Human review is used for exception or protected-risk conditions, and fulfilment terminates at a mock-only executor.

The current business scope includes:

- request intake, case creation and duplicate-request signals;
- preservation-age and condition-of-release eligibility;
- identity assurance;
- tax-detail completeness;
- destination-account ownership verification;
- balance and restricted-holding validation;
- effective-date calculation;
- protected risk routing;
- deterministic policy decisioning;
- human approval or request-for-information;
- idempotent mock-only execution;
- completion reconciliation;
- outcome communication;
- evidence retrieval, traceability and hash-linked audit.

Knowledge-only questions are routed to retrieval and do not create a business workflow. Explicit action requests enter the withdrawal pipeline.

## 3. Personas and trust boundaries

| Persona / actor          | Implemented responsibility                                                                                         | Key trust boundary                                                                          |
| ------------------------ | ------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------- |
| Member / viewer          | Submit a synthetic withdrawal, acknowledge consent, view own cases/workflows, provide case evidence when requested | Can see only own member-scoped workflows and case evidence; cannot list or decide approvals |
| Administrator / owner    | Review application state, evidence, governance information and tenant-scoped runtime data                          | Privileged tenant role; cannot rely on browser-supplied identity                            |
| Approver                 | Review pending withdrawal decisions, request documents, approve/reject, invoke approved mock execution             | Decision identity is derived from authenticated JWT; requester cannot approve own request   |
| BFF / middleware         | Browser session boundary, token retention, proxying, WebSocket progress, origin/rate controls                      | Browser never stores access/refresh JWTs                                                    |
| Tenant Identity Service  | Users, tenants, roles, access/refresh token lifecycle and synthetic member profile                                 | Signed identity and revocation/introspection boundary                                       |
| Withdrawal API           | Tenant-scoped workflow, orchestration, evidence, approvals, persistence and governance                             | Requires user JWT and optional service boundary token                                       |
| 16-agent business colony | Specialist reasoning and deterministic control explanations                                                        | Cannot override deterministic eligibility/risk/decision/execution controls                  |
| Mock Withdrawal Executor | Simulated approved execution                                                                                       | No live payment/provider SDK; zero real payment calls                                       |

## 4. Implemented architecture

```mermaid
flowchart LR
    UI[React / Vite UI :5173] -->|HTTP + WebSocket / HttpOnly session| BFF[FastAPI BFF :9000]
    BFF -->|JWT + service token + X-Request-ID| API[Withdrawal FastAPI :8000]
    BFF -->|login / refresh / logout / register| IAM[Tenant Identity Service :8100]
    API -->|token introspection + member context| IAM
    API --> DB[(Withdrawal SQLite)]
    BFF --> SESS[(BFF Session SQLite)]
    IAM --> IDDB[(Tenant SQLite)]
    API --> RAG[Governed Evidence / RAG]
    API --> ORCH[Withdrawal Orchestrator]
    ORCH --> AGENTS[16-Agent Business Colony]
    AGENTS --> RAG
    ORCH --> HITL[Human Decision]
    HITL --> MOCK[Mock-Only Executor]
    MOCK -->|simulated member-balance debit| IAM
```

### 4.1 Runtime services

| Service                 | Port | Responsibility                                                                                               |
| ----------------------- | ---: | ------------------------------------------------------------------------------------------------------------ |
| React / Vite UI         | 5173 | Member, administrator and approver experience                                                                |
| BFF / middleware        | 9000 | HttpOnly session, identity forwarding, request correlation, REST / WebSocket proxy, origin and rate controls |
| Withdrawal API          | 8000 | Withdrawal orchestration, business agents, evidence/RAG, approvals, reports, mock execution and audit        |
| Tenant Identity Service | 8100 | Synthetic tenants/users/roles, access and refresh JWTs, revocation/introspection and member account profile  |

## 5. Business workflow

The implemented end-to-end path is:

1. Member authenticates through the BFF.
2. BFF stores access/refresh tokens server-side and returns an HttpOnly session cookie.
3. Member submits an amount and explicit sandbox consent from the Operations UI.
4. BFF forwards the request and identity context to the Withdrawal API.
5. Intent classification separates conversation, knowledge-only and withdrawal-analysis requests.
6. Retrieval runs before the business-agent sequence.
7. A tenant-scoped withdrawal case and workflow are created.
8. The 16-agent colony executes in sequence, subject to deterministic hard stops.
9. AG-09 computes the canonical route: `declined`, `request_information`, `human_review` or `straight_through`.
10. Missing consent or exception conditions can require human review.
11. A named approver may approve, reject or request additional documents.
12. If documents are requested, only the originating member may upload case-scoped evidence; the workflow returns to pending review.
13. Approved requests may invoke the idempotent mock-only executor.
14. Completion/reconciliation/communication/audit agent states are updated.
15. A masked completion or terminal-decision report is available.
16. No step performs a real payment or pension mutation.

### 5.1 Key workflow statuses

`declined`, `documents_requested`, `awaiting_approval`, `ready_for_mock_execution`, `approved`, `rejected`, `mock_succeeded`, and `mock_rolled_back` are used across workflow/case transitions.

## 6. Business-agent colony

The registry contains **16 agents, AG-00 through AG-15**. AG-00 is the journey orchestrator and AG-01 through AG-15 are specialist/control roles.

| ID    | Agent                           | Responsibility                                           | Mode / risk        |
| ----- | ------------------------------- | -------------------------------------------------------- | ------------------ |
| AG-00 | Journey Orchestrator            | Coordinate shared state, handoffs and control gates      | READ / L2          |
| AG-01 | Intake and Case Agent           | Validate input and duplicate-case signals                | READ / L2          |
| AG-02 | Eligibility and Rules Agent     | Evaluate preservation-age and condition-of-release rules | READ / L2          |
| AG-03 | Identity and Assurance Agent    | Evaluate identity assurance and step-up needs            | READ / L2          |
| AG-04 | Tax Detail Agent                | Validate tax-detail completeness without exposing values | BOUNDED WRITE / L2 |
| AG-05 | Bank Validation Agent           | Verify destination-account ownership token               | BOUNDED WRITE / L3 |
| AG-06 | Balance and Holdings Agent      | Validate amount and restricted-holding constraints       | READ / L2          |
| AG-07 | Effective Date Agent            | Apply business-day and cutoff controls                   | READ / L2          |
| AG-08 | Risk Signal Agent               | Combine protected risk indicators into a reason category | READ / L3          |
| AG-09 | Decision and Policy Agent       | Compute allow, decline or human-review routing           | READ / L3          |
| AG-10 | Human Review Agent              | Prepare evidence bundle for a named decision             | BOUNDED WRITE / L3 |
| AG-11 | Transaction Orchestration Agent | Hold or invoke the approved mock withdrawal rail         | TRANSACTION / L3   |
| AG-12 | Completion Verification Agent   | Reconcile simulated completion state                     | READ / L2          |
| AG-13 | Communication Agent             | Prepare an approved outcome communication                | BOUNDED WRITE / L2 |
| AG-14 | Evidence and Audit Agent        | Package reasoning, handoffs and evidence references      | BOUNDED WRITE / L3 |
| AG-15 | Factory Validation Agent        | Validate agent contracts, evidence use and gate state    | READ / L2          |

### 6.1 Deterministic hard stops

- If AG-02 fails eligibility, AG-03 through AG-08 are skipped without LLM calls.
- AG-09 still records the declined route.
- If AG-09 produces a hard stop, AG-10 through AG-13 are skipped.
- AG-14 and AG-15 remain available to preserve trace/evidence and validate control state.

## 7. Core decision rules

The deterministic implementation currently uses these prototype controls:

- Eligibility passes when `member_age >= preservation_age` **and** `condition_of_release == true`.
- Identity passes at assurance level 2 or higher.
- Tax details must be complete.
- Destination bank ownership must be verified.
- A restricted holding prevents a normal full-withdrawal path and drives a request-for-information condition.
- Protected risk factors include recent profile change, duplicate request, high value (`amount >= 250000` in the synthetic implementation), low identity assurance and unverified bank ownership.
- Risk is `Low`, `Medium` or `High` based on protected factor count.
- AG-09 routes:
  - `declined` for eligibility hard stop;
  - `request_information` for incomplete tax details or restricted holdings;
  - `human_review` for other protected-risk / identity / bank exceptions;
  - `straight_through` when deterministic controls pass.
- Member consent is separately required before approval.
- Approval does not itself move funds.
- Mock execution requires an approved, tenant-matched decision and is idempotent.

These thresholds and rules are prototype/synthetic controls, not production policy.

## 8. Evidence / RAG model

The current application contains a local, tenant-scoped evidence store.

Supported file types: `.txt`, `.md`, `.csv`, `.json`, `.xlsx`, `.pdf`, `.docx`.

Current ingestion behavior:

- text extraction by file type;
- sentence/paragraph-aware chunking;
- default chunk size 900 characters with 140-character overlap;
- semantic token expansion using domain concepts and character trigrams;
- 384-dimension local hashed vectors;
- persisted semantic tokens and vectors;
- search score of 80% cosine semantic similarity + 20% lexical overlap;
- best chunk per document returned to reduce duplicate citations;
- collection and tenant filtering;
- case-scoped evidence restricted to the owning member or privileged roles.

Agent evidence is additionally filtered using agent-specific domain terms and document reuse is capped across specialists.

The application starts with a masked `Digital Withdrawal Operating Model` seed document. Owners/admins can add governed tenant evidence; members can add evidence only to their own case and, when requested, satisfy a human-review document request.

## 9. LLM and deterministic reasoning

The LLM adapter supports Azure OpenAI or an OpenAI-compatible endpoint. LLM credentials are optional.

- Each specialist receives only its declared responsibility, masked case facts, accumulated shared state and scoped evidence.
- The LLM is asked to explain the deterministic result, not replace the control result.
- Raw identity/tax/bank details are not deliberately sent to the specialist prompt.
- Evidence is explicitly delimited as untrusted reference data.
- Provider failure, malformed output, unsafe output or contradiction with deterministic controls falls back to deterministic reasoning.
- Trace mode records `llm`, `deterministic_fallback`, `deterministic_control` or `human_decision`.
- The system prompt prohibits claims that funds moved.

## 10. API and interface surface

### 10.1 Withdrawal API

Key business endpoints include:

- `GET /api/health`
- `GET /api/dashboard`
- `GET /api/agents`
- `GET /api/governance/controls`
- `POST /api/tenant/bootstrap`
- `GET /api/cases`
- `POST /api/chat`
- `POST /api/chat/stream`
- `GET /api/workflows`
- `GET /api/workflows/{workflow_id}/report`
- `GET /api/approvals`
- `POST /api/approvals/{approval_id}/decision`
- `POST /api/approvals/{approval_id}/mock-execute`
- `GET /api/mock-executions`
- `POST /api/rag/search`
- `GET /api/documents`
- `GET /api/documents/{document_id}/preview`
- `GET /api/evidence/integrity`
- `GET /api/diagnostics`
- `POST /api/documents`

### 10.2 BFF

The BFF provides browser-safe authentication/session endpoints, business API proxy routes and `/ws/{session_id}` streaming. It forwards `Authorization`, `X-Internal-Token` where configured, and `X-Request-ID` to the Withdrawal API.

### 10.3 Tenant Identity Service

Key interfaces:

- login, register, current identity, introspection, refresh and logout;
- member account/profile lookup;
- internal synthetic-account debit used by successful mock execution.

## 11. Data and persistence

### 11.1 Withdrawal database

Business tables:

- `withdrawal_cases`
- `workflows`
- `approvals`
- `documents`
- `chunks`
- `mock_executions`
- `audit_events`

Agent traces, completion reports and decision state are stored inside workflow `result_json`, not separate dedicated business tables.

### 11.2 Tenant identity database

- `tenants`
- `users`
- `member_profiles`
- `refresh_tokens`
- `revoked_access`

### 11.3 BFF session database

- `sessions`

SQLite runs with WAL mode and busy timeouts for local/AVD use. Production must replace local persistence with managed relational/session services and controlled migrations.

## 12. Security and governance controls

Implemented prototype controls include:

- signed HS256 JWT identity with required `sub`, `tenant_id`, `roles`, `jti`, `iat`, `exp`;
- token introspection / revocation checks at the Withdrawal API boundary;
- server-side BFF storage of access/refresh tokens;
- HttpOnly, SameSite=Lax session cookie; Secure flag for TLS environments;
- origin checks for browser mutations and WebSocket origin validation;
- per-instance BFF rate limiting;
- optional BFF-to-API service token, compared in constant time;
- tenant filtering on business persistence;
- member-level filtering for own cases/workflows/private case evidence;
- role-gated approval and evidence operations;
- approval actor derived from authenticated identity;
- four-eyes control preventing requester self-approval;
- prompt-injection pattern rejection;
- bounded evidence upload type/size;
- SHA-256 tenant-specific hash chaining of audit events;
- request/correlation IDs across browser-facing and backend activity;
- deterministic control plane for eligibility, risk and execution;
- mock-only execution with explicit `real_payment_calls: 0`.

## 13. Frontend journeys

The UI exposes role-specific experiences:

### Member

- account summary;
- Operations / synthetic withdrawal submission;
- live 16-agent progress;
- own request list and outcome reason;
- requested/proactive case evidence submission;
- grounded Q&A;
- runtime colony view;
- evidence trace and completion report.

### Administrator / owner

- runtime colony;
- evidence explorer;
- tenant-scoped governance / diagnostics;
- business documents and workflow visibility.

### Approver

- backend decision queue;
- view masked request facts, route, risk and evidence;
- approve, reject or request documents;
- run mock execution only after approval.

## 14. Observability and audit

- API/BFF/Tenant services emit structured operational logs.
- `X-Request-ID` is generated or propagated through the BFF and API.
- Workflow traces persist per-agent status, summary, deterministic summary, reasoning, reasoning mode, handoff, evidence references and timestamps.
- Audit events are tenant-scoped and SHA-256 hash chained.
- Completion reports are deterministic, masked Markdown generated from persisted workflow facts.
- Local diagnostic endpoints expose safe runtime status; enterprise telemetry/SIEM remains a production gate.

## 15. Deployment baseline

Current prototype runtime:

- Python 3.12 container image for Python services;
- React 19.3 and Vite 8.2;
- FastAPI / Uvicorn;
- SQLite/WAL local persistence;
- Docker Compose or Windows launcher scripts;
- four runtime services on ports 5173, 8000, 8100 and 9000;
- optional Azure OpenAI / OpenAI-compatible model;
- deterministic operation without an LLM.

## 16. Current verification baseline

The 26-Sep-2026 release audit records:

- 53 automated tests passed;
- production frontend build passed;
- cold-start deployed smoke suite: 24 passed, 0 failed;
- administrator browser surface audit completed without request/console errors;
- member journey verified for consent, progress, human review, evidence and user-scoped audit;
- responsive 488px browser audit showed no horizontal document overflow.

This is a prototype/release baseline, not a production certification.

## 17. Production adoption gates

Production use requires, at minimum:

- enterprise IAM/MFA;
- private TLS ingress and WAF/API gateway controls;
- managed secrets/workload identity;
- managed relational database and shared encrypted session service;
- distributed rate limiting;
- externally immutable audit/telemetry and SIEM integration;
- records retention/privacy controls;
- approved source-system and payment adapters;
- reconciliation, compensation/recovery and operational ownership;
- model-risk evaluations;
- threat, penetration, accessibility, load, resilience and recovery testing.
