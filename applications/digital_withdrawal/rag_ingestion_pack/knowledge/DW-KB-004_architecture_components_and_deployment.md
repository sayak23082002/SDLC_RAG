---
document_id: DW-KB-004
application_id: DIGITAL_WITHDRAWAL
application_version: release-baseline-2026-09-26
rag_scope_id: digital_withdrawal
title: Digital Withdrawal Architecture, Components and Deployment
knowledge_category: architecture
canonicality: curated
consumer_agents:
- SDLC-01
- SDLC-03
- SDLC-04
- SDLC-05
sensitivity: synthetic_or_masked
synthetic_only: true
source_paths:
- README.md
- docs/CURRENT-TECHNICAL-BLUEPRINT.md
- docs/architecture.puml
- DEVELOPER-GUIDE.md
- bff_service/app.py
- tenant_service/app.py
- backend/app/main.py
- docker-compose.yml
- Dockerfile
- frontend/package.json
- requirements.txt
- docs/adr/0001-production-persistence.md
---

# Digital Withdrawal Architecture, Components and Deployment

## Logical topology

```text
Browser / React-Vite
    |
    | HttpOnly browser session + REST/WebSocket
    v
FastAPI BFF / Middleware
    |                         |
    | JWT + service token     | Authentication / refresh / logout
    v                         v
Withdrawal FastAPI        Tenant Identity Service
    |                         |
    |                         +--> Tenant / User / Member Profile SQLite
    |
    +--> Withdrawal SQLite
    +--> Governed Evidence / RAG
    +--> 16-Agent Orchestrator
            |
            +--> Human Approval
                    |
                    +--> Mock-Only Withdrawal Executor
```

## Components

### React / Vite UI
- React 19.3 / Vite 8.2.
- Browser-facing member/admin/approver experience.
- Uses BFF as the primary front door.
- WebSocket path provides streamed orchestration events.

### BFF / middleware
- FastAPI.
- Port 9000 in local/AVD baseline.
- Stores access/refresh JWTs in a durable SQLite session store.
- Browser receives only an HttpOnly session cookie.
- Adds `X-Request-ID`.
- For Withdrawal API calls, forwards user JWT and optional service token.
- Applies browser mutation origin checks and rate limits.
- Performs proactive refresh.

### Withdrawal API / orchestration service
- FastAPI, API version 2.1.0 in source.
- Port 8000.
- Business APIs, RAG, business-agent orchestration, approvals, reporting, diagnostics, mock execution and audit.
- Validates signed identity and active token state.

### Tenant Identity Service
- FastAPI, service version 2.0.0.
- Port 8100.
- Synthetic tenant registration and users.
- Access/refresh JWT issuance.
- Revocation/introspection.
- Synthetic member profile / available balance.
- Internal debit used only by the mock execution path.

## Local persistence

- Withdrawal DB: SQLite/WAL.
- Tenant DB: SQLite/WAL.
- BFF session DB: SQLite/WAL.
- Short transactions and busy timeouts are used for the sandbox baseline.
- Production requires managed relational/session services.

## Runtime ports

| Component | Port |
|---|---:|
| UI | 5173 |
| Withdrawal API | 8000 |
| Tenant service | 8100 |
| BFF | 9000 |

## Container / launcher baseline

- Python 3.12 Docker image.
- Docker Compose defines tenant, API, BFF and frontend services.
- Windows setup/run scripts support local/AVD demonstrations.
- Node.js is needed to build the UI from source.
- LLM configuration is optional.

## Deployment boundary

Supported current boundary:

- local development;
- Windows AVD;
- architecture review;
- controlled demonstrations;
- adapter prototyping;
- customer-sandbox evaluation.

Production is explicitly outside the supplied baseline.
