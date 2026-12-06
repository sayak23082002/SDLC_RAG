---
document_id: DW-KB-012
application_id: DIGITAL_WITHDRAWAL
application_version: release-baseline-2026-09-26
rag_scope_id: digital_withdrawal
title: Digital Withdrawal Non-Functional Requirements and Production Boundaries
knowledge_category: nfr_constraints
canonicality: curated
consumer_agents:
- SDLC-02
- SDLC-03
- SDLC-04
- SDLC-05
sensitivity: synthetic_or_masked
synthetic_only: true
source_paths:
- README.md
- DEVELOPER-GUIDE.md
- docs/adr/0001-production-persistence.md
- CODE-REVIEW.md
- docs/CURRENT-TECHNICAL-BLUEPRINT.md
- RELEASE-AUDIT-2026-09-26.md
- docker-compose.yml
- bff_service/app.py
- backend/app/runtime.py
---

# Digital Withdrawal Non-Functional Requirements and Production Boundaries

## Security / privacy

Current prototype demonstrates:

- tenant-scoped authorization;
- member-level record/evidence isolation;
- HttpOnly browser session;
- token revocation/introspection;
- service-boundary token;
- origin and rate controls;
- upload type/size constraints;
- prompt-injection rejection;
- data minimization/masking;
- four-eyes approval;
- hash-linked audit.

Production still requires enterprise IAM/MFA, managed secrets, network controls and formal threat/privacy assurance.

## Reliability / failure containment

- deterministic fallback when LLM provider fails;
- hard-stop agents are skipped without unnecessary model/tool work;
- GET requests in BFF use bounded retry/backoff;
- mock execution is idempotent per approval;
- workflow/audit state persists locally;
- forced mock failure records rollback outcome.

## Observability

- JSON operational logging;
- request/correlation ID;
- tenant/user context in safe logs;
- diagnostics endpoint;
- agent trace with timing/status/evidence/reasoning mode;
- audit hash-chain integrity check.

Enterprise APM/SIEM and distributed tracing remain production gates.

## Performance / scalability

Current persistence and rate controls are intended for local/AVD/sandbox use. SQLite, in-process rate buckets and single-node session persistence are not the production-scale architecture.

## Portability

- FastAPI / REST / JSON / JWT / WebSocket;
- OCI/Docker deployment;
- Azure OpenAI or OpenAI-compatible optional LLM;
- deterministic operation without LLM;
- no proprietary vector database required in current sandbox RAG.

## Accessibility / responsive behavior

The release audit verified a 488px viewport without horizontal overflow. Formal production accessibility evidence remains a required gate.

## Data retention / records

The prototype keeps local persistence and hash-linked audit, but production retention, privacy lifecycle, WORM/external immutable audit and backup/recovery policies remain organization-owned requirements.

## Production replacements / gates

- managed relational database;
- shared encrypted session/cache;
- enterprise IAM/MFA;
- private TLS ingress / WAF / API gateway;
- managed secrets / workload identity;
- approved source-system and live transaction adapters;
- distributed rate limits;
- SIEM/APM;
- retention/privacy governance;
- model evaluation / prompt-model version governance;
- SAST/DAST/dependency policy/penetration;
- load/resilience/recovery testing;
- operational runbooks and support ownership.

## Financial execution boundary

The supplied build must not be represented as a production funds-movement platform. The executor is explicitly mock-only and records zero real-payment calls.
