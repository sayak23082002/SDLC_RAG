# Architecture Compliance - Consolidated Release 1 RAG Build

## Target architecture

Generic RAG Engine + Pluggable Application Profile + Pluggable Application RAG Pack, with one shared application-scoped Chroma knowledge base and external agent-specific retrieval policy.

## Compliance matrix

| Requirement | Final implementation | Status |
|---|---|---|
| Generic engine separate from application data | Generic modules under `rag/`; Digital Withdrawal under `applications/digital_withdrawal/` | Implemented |
| Profile loaded once / shared context | `ApplicationRAGRuntime` resolves immutable `ApplicationContext`; agents do not parse YAML | Implemented |
| Curated-only ingestion | Manifest-enabled `docs/`/`knowledge/` only; source catalogue enforces `raw_ingest=NO` | Implemented |
| SHA-256 integrity/change detection | Hash verified pre-ingestion; unchanged docs skipped | Implemented |
| Section-aware hierarchy | Full Markdown heading path retained per chunk | Implemented |
| Table/line preservation | Line-aware chunking with configurable size/overlap | Implemented |
| Ollama `mxbai-embed-large` | Provider abstraction + Ollama `/api/embed`; 1024 dimensions enforced | Implemented |
| Persistent + HTTP Chroma | `ChromaStore` supports both via `.env` | Implemented |
| Application scope before retrieval | Chroma `where` enforces `application_id` + `rag_scope_id` | Implemented |
| Agent hard allow-list | `consumer_agents` propagated to chunks and scalar `consumer_sdlc_*` flags used in Chroma filter | Implemented |
| Agent Retrieval Matrix active at runtime | `agent_retrieval_matrix.csv` parsed/validated; priority docs/categories loaded and used for preferred candidate query/ranking | Implemented |
| One RAG shared by SDLC-01..05 | Single `digital_withdrawal` collection; no per-agent stores | Implemented |
| Canonical evidence preference | Configurable canonicality ranking bonus | Implemented |
| Structured evidence contract | Document/chunk/category/text/score/canonicality/section/provenance/application/policy fields returned | Implemented |
| Idempotent incremental updates | Unchanged hash skip; changed document upsert; stale old chunk deletion | Implemented |
| Controlled rebuild | Explicit `--confirm-collection` required | Implemented |
| Collection inspection/isolation | `inspect` and `collections` CLI commands | Implemented |
| Logical export/import | Version-independent v2 export with embeddings, build metadata and checksums | Implemented |
| Replace import safety | Explicit collection confirmation required | Implemented |
| Direct stage inputs remain outside RAG | Preserved in external matrix; profile/CR baseline ingestion flags are false | Implemented |
| Beneficiary Nomination not baseline | Automated negative test + curated corpus validation | Implemented |
| No generic ZIP16 dependency | Generic `rag/` modules contain no ZIP16 imports or references | Implemented |
| Automated tests | 13 tests executed in build environment | Implemented |
| Live AVD Ollama/Chroma acceptance | Must be performed in target AVD | Pending environment execution |

## Agent-specific separation

The final runtime enforces three layers in order:

1. **Application boundary** - `application_id` and `rag_scope_id` from the globally resolved ApplicationContext.
2. **Agent permission/relevance boundary** - manifest `consumer_agents`, materialised as scalar Chroma metadata flags and applied before vector search.
3. **Agent retrieval policy** - matrix priority documents/derived categories plus knowledge/retrieval goal, used for preferred candidate selection and ranking.

Semantic similarity is therefore applied only inside the permitted application/agent scope.

## Authoritative agent roles

The executable bundle follows the supplied retrieval matrix:

- SDLC-01 - Source Intake
- SDLC-02 - Requirements & User Stories
- SDLC-03 - Solution Architecture
- SDLC-04 - Backend / API Design
- SDLC-05 - Frontend / Component Design

These names/roles are authoritative for the build.
