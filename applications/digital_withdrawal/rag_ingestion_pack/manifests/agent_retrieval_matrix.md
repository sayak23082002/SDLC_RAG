# SDLC-01 to SDLC-05 Agent Retrieval Matrix

## SDLC-01 — Source Intake

- **Direct input:** Change Request / CRD (run-specific, not baseline RAG)
- **Priority RAG documents:** DW-SDD-001; DW-KB-001; DW-KB-002; DW-KB-003; DW-KB-004; DW-KB-007; DW-KB-010; DW-KB-011
- **Knowledge needed:** Application purpose/capabilities, existing workflow, business colony, current architecture, governance/security constraints, current-state evidence, implemented rules.
- **Retrieval goal:** Understand current application baseline and identify impacted areas without embedding CR-specific data into permanent RAG.

## SDLC-02 — Requirements & User Stories

- **Direct input:** Approved SDLC-01 output
- **Priority RAG documents:** DW-KB-001; DW-KB-002; DW-KB-003; DW-KB-006; DW-KB-007; DW-KB-009; DW-KB-010; DW-KB-011; DW-KB-012
- **Knowledge needed:** Business rules, actors, current states, NFR/security constraints, data/audit implications, UI/persona behavior, existing acceptance expectations.
- **Retrieval goal:** Produce requirements, FR/NFR, user stories and acceptance criteria grounded in existing application constraints.

## SDLC-03 — Solution Architecture

- **Direct input:** Approved SDLC-02 output
- **Priority RAG documents:** DW-SDD-001; DW-KB-003; DW-KB-004; DW-KB-005; DW-KB-006; DW-KB-007; DW-KB-008; DW-KB-009; DW-KB-012
- **Knowledge needed:** Current topology, service boundaries, interfaces, agent orchestration, persistence, security, RAG and deployment constraints.
- **Retrieval goal:** Design the change against the current technical architecture and identify required architecture version changes.

## SDLC-04 — Backend / API Design

- **Direct input:** Approved SDLC-03 output
- **Priority RAG documents:** DW-KB-002; DW-KB-003; DW-KB-004; DW-KB-005; DW-KB-006; DW-KB-007; DW-KB-008; DW-KB-011; DW-KB-012
- **Knowledge needed:** API routes/models, orchestration, data schema, security, RAG, deterministic controls and execution gates.
- **Retrieval goal:** Produce backend/API/component changes that preserve business and governance invariants.

## SDLC-05 — Frontend / Component Design

- **Direct input:** Approved SDLC-03 output
- **Priority RAG documents:** DW-KB-001; DW-KB-002; DW-KB-004; DW-KB-005; DW-KB-007; DW-KB-009; DW-KB-010; DW-KB-012
- **Knowledge needed:** Personas, journeys, BFF/gateway contracts, current UI states, approval/evidence flows, security/accessibility/responsive expectations.
- **Retrieval goal:** Produce frontend component/journey changes aligned to current business roles and backend contracts.

