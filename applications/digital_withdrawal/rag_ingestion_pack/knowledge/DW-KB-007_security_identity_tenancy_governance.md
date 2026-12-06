---
document_id: DW-KB-007
application_id: DIGITAL_WITHDRAWAL
application_version: release-baseline-2026-09-26
rag_scope_id: digital_withdrawal
title: Digital Withdrawal Security, Identity, Tenancy and Governance
knowledge_category: security_governance
canonicality: curated
consumer_agents:
- SDLC-01
- SDLC-02
- SDLC-03
- SDLC-04
- SDLC-05
sensitivity: synthetic_or_masked
synthetic_only: true
source_paths:
- backend/app/security.py
- bff_service/app.py
- tenant_service/app.py
- backend/app/main.py
- backend/app/runtime.py
- README.md
- DEVELOPER-GUIDE.md
- backend/app/mock_executor.py
- DEFECT-REMEDIATION.md
- REMEDIATION-2026-09-24.md
- FUNCTIONAL-REMEDIATION-2026-09-26.md
---

# Digital Withdrawal Security, Identity, Tenancy and Governance

## Identity model

The Tenant Identity Service issues HS256 JWTs with required claims:

- `sub`
- `tenant_id`
- `roles`
- `jti`
- `iat`
- `exp`

The Withdrawal API verifies the token and can actively introspect it through the Tenant service. Revoked or inactive tokens are rejected.

## Browser/BFF trust boundary

- Browser credentials go to the BFF.
- Access and rotating refresh tokens remain server-side.
- Browser receives an HttpOnly, SameSite=Lax session cookie.
- Secure cookie flag is enabled in TLS deployment.
- BFF proactively refreshes near-expiry access tokens.
- Logout revokes access `jti`, revokes refresh tokens and clears the BFF session.

## Service-to-service boundary

The Withdrawal API can require a separate internal service token from the BFF. It is constant-time compared and does not replace user/tenant authorization.

## Role model

Observed roles:

- `viewer` — member;
- `owner`;
- `admin`;
- `approver`.

### Member
Can submit/track own cases and upload only to owned case evidence. Cannot list or decide approvals.

### Owner/admin
Can manage tenant evidence and governance views.

### Approver
Can list and decide withdrawal approvals and invoke mock execution after approval.

## Tenant isolation

Business/evidence/audit records include tenant ID. API queries filter by tenant. Member/viewer paths additionally filter own user/workflow where needed.

## Four-eyes approval

Approval identity comes from the authenticated JWT. The requester cannot approve their own withdrawal.

## Consent control

The Member UI requires explicit acknowledgement. The backend binds consent to workflow ID, amount, currency and destination suffix, hashes the bound facts and audits the acknowledgement. Approval is refused if consent is absent.

## Browser controls

- origin allow list for browser mutations;
- WebSocket origin check;
- per-instance rate limits;
- request correlation ID;
- bounded upload streaming;
- session expiry.

## Prompt / LLM controls

- known prompt-injection patterns are rejected before model access;
- untrusted evidence is explicitly delimited;
- sensitive values are masked/tokenized for reasoning/logging/evidence;
- unsafe or control-inconsistent model output falls back deterministically;
- deterministic controls remain authoritative.

## Evidence controls

- allowed file types;
- maximum upload bytes;
- tenant scoping;
- role scoping;
- case ownership checks;
- document hash/audit event;
- case evidence hidden from unrelated members.

## Audit integrity

New audit events are SHA-256 hash chained separately within each tenant. The runtime can verify the chain. Production immutability still requires an external append-only/WORM/SIEM-class store.

## Execution governance

- no live payment SDK;
- mock execution only after approved decision;
- idempotency enforced per tenant/approval;
- explicit zero real-payment calls;
- reconciliation/report generated after execution.

## Production gates

Enterprise IAM/MFA, managed secrets, TLS/WAF, shared sessions, managed databases, immutable external audit, observability/SIEM, production adapters and formal security/resilience assurance remain outside the prototype.
