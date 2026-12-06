# SDLC-01 / SDLC-02 Retrieval Smoke Tests

These tests validate the application baseline independently of any specific change request. Expected documents are guidance; semantic ranking may vary, but at least one high-priority document should appear in the top results and the answer/evidence must be traceable.

| ID | Consumer | Query | Expected high-priority evidence | Pass condition |
|---|---|---|---|---|
| R01 | SDLC-01 | What business capabilities and personas does the Digital Withdrawal application currently support? | DW-KB-001, DW-SDD-001 | Relevant business context appears in top 3 and cites curated source |
| R02 | SDLC-01 | Describe the current full-withdrawal workflow, decision routes and hard-stop behavior. | DW-KB-002, DW-KB-003, DW-KB-011 | Workflow/rules evidence appears in top 3 |
| R03 | SDLC-01 | What are the current application architecture and major runtime components? | DW-SDD-001, DW-KB-004 | Four-service architecture evidence appears in top 3 |
| R04 | SDLC-01 | What security, tenancy and human-approval constraints apply to the current application? | DW-KB-007, DW-KB-011 | Security/governance evidence appears in top 3 |
| R05 | SDLC-02 | What functional rules determine eligibility, identity, tax, destination account, balance, risk and policy route? | DW-KB-011, DW-KB-003, DW-KB-002 | Deterministic rule evidence appears in top 3 |
| R06 | SDLC-02 | What personas and user journeys must requirements preserve? | DW-KB-009, DW-KB-001 | Member/admin/approver journey evidence appears in top 3 |
| R07 | SDLC-02 | What current data, persistence and audit constraints are relevant to new requirements? | DW-KB-006, DW-KB-007 | Data/audit evidence appears in top 3 |
| R08 | SDLC-02 | What non-functional and production-boundary constraints should be captured in requirements? | DW-KB-012, DW-KB-007 | NFR/production-boundary evidence appears in top 3 |
| R09 | SDLC-02 | What current acceptance evidence should influence regression and acceptance criteria? | DW-KB-010 | Acceptance evidence appears in top 3 |
| R10 | Shared | How does the current application retrieve evidence and use optional LLM reasoning without overriding deterministic controls? | DW-KB-008, DW-KB-003 | RAG/LLM/control evidence appears in top 3 |

## Negative checks

- A query about a new CR must not retrieve a document claiming that the proposed feature already exists in the current baseline.
- Queries must not surface raw legacy SDLC runtime/configuration as Digital Withdrawal application knowledge.
- Queries must not expose credentials, local `.env` data or runtime session/user database contents.

## SDLC-03 to SDLC-05 readiness probes

Optional early probes:

- Architecture: current topology, interfaces, persistence and security -> SDD / DW-KB-004/005/006/007.
- Backend/API: routes, models, orchestration, deterministic controls -> DW-KB-005/006/011.
- Frontend: member/admin/approver journeys and BFF gateway behavior -> DW-KB-009/005.
