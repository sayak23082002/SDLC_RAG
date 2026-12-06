---
document_id: DW-KB-005
application_id: DIGITAL_WITHDRAWAL
application_version: release-baseline-2026-09-26
rag_scope_id: digital_withdrawal
title: Digital Withdrawal API and Interface Contracts
knowledge_category: api_interfaces
canonicality: curated
consumer_agents:
- SDLC-03
- SDLC-04
- SDLC-05
sensitivity: synthetic_or_masked
synthetic_only: true
source_paths:
- DEVELOPER-GUIDE.md
- backend/app/main.py
- bff_service/app.py
- tenant_service/app.py
- frontend/src/gateway.js
- backend/app/models.py
- backend/app/orchestrator.py
- backend/app/mock_executor.py
---

# Digital Withdrawal API and Interface Contracts

## Browser to BFF

The browser communicates with the BFF over HTTP and WebSocket.

Browser-side gateway behavior:

- credentials use `credentials: include`;
- a request ID is generated for HTTP calls;
- a 401 triggers one refresh attempt through `/api/auth/refresh`;
- WebSocket orchestration uses `/ws/{session_id}`;
- streamed frames include connection/auth, agent progress, bot message, final result and errors.

## BFF authentication / session routes

- `POST /api/auth/login`
- `POST /api/auth/register`
- `GET /api/auth/me`
- `GET /api/account`
- `POST /api/auth/refresh`
- `POST /api/auth/logout`

The BFF never returns the raw access/refresh JWT to browser JavaScript after login; it stores them in the server-side session.

## BFF business proxy routes

Application-relevant routes include:

- `GET /api/agents/total_agents`
- `GET /api/insights/summary`
- `GET /api/cases`
- `POST /api/chat`
- `GET /api/documents/list`
- `GET /api/documents/{document_id}/preview`
- `GET /api/evidence/integrity`
- `GET /api/workflows`
- `GET /api/workflows/{workflow_id}/report`
- `GET /api/approvals`
- `GET /api/diagnostics`
- `GET /api/governance/controls`
- `POST /api/approvals/{approval_id}/decision`
- `POST /api/approvals/{approval_id}/mock-execute`
- `GET /api/mock-executions`
- `POST /api/retrieval/search`
- `POST /api/documents/upload`
- `WS /ws/{session_id}`

## Withdrawal API

### Health and runtime
- `GET /api/health`
- `GET /api/dashboard`
- `GET /api/agents`
- `GET /api/governance/controls`
- `GET /api/diagnostics`

### Tenant/bootstrap
- `POST /api/tenant/bootstrap`

### Withdrawal journey
- `GET /api/cases`
- `POST /api/chat`
- `POST /api/chat/stream`
- `GET /api/workflows`
- `GET /api/workflows/{workflow_id}/report`

### Human decision and execution
- `GET /api/approvals`
- `POST /api/approvals/{approval_id}/decision`
- `POST /api/approvals/{approval_id}/mock-execute`
- `GET /api/mock-executions`

### Evidence / RAG
- `POST /api/rag/search`
- `GET /api/documents`
- `GET /api/documents/{document_id}/preview`
- `POST /api/documents`
- `GET /api/evidence/integrity`

## Tenant Identity Service

- `GET /health`
- `POST /auth/login`
- `POST /auth/register`
- `GET /auth/me`
- `GET /auth/introspect`
- `POST /auth/refresh`
- `POST /auth/logout`
- `GET /users/me`
- `GET /users/me/account`
- `GET /tenants/me`
- `POST /internal/accounts/debit`

## Key request models

### WithdrawalInput
- product: `Retirement account` or `Pension account`;
- amount: > 0 and <= 5,000,000;
- currency: AUD / USD / GBP / EUR;
- member age;
- preservation age;
- condition of release;
- identity assurance level 0..3;
- tax details complete;
- bank account verified;
- restricted holding;
- recent profile change;
- duplicate request;
- member consent acknowledged.

### ChatRequest
- message;
- top_k;
- optional case.

### SearchRequest
- query;
- top_k;
- optional collection.

### ApprovalDecision
- decision: `approved`, `rejected`, `modified`;
- note.

### MockExecutionRequest
- actor is overwritten/derived through the trusted path at BFF execution;
- force-failure switch exists for controlled test scenarios.

## Service trust headers

Withdrawal API calls may carry:

- `Authorization: Bearer <user JWT>`;
- `X-Internal-Token`;
- `X-Request-ID`.

The API derives user/tenant/roles from the validated JWT, not browser-supplied identity fields.
