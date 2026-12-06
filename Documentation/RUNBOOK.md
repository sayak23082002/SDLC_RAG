# SEL SDLC Chroma RAG - AVD Build and Operations Runbook

This runbook describes how to build the Digital Withdrawal application-scoped RAG directly inside a Windows AVD from this consolidated bundle. It does not require a prebuilt RAG export.

## 1. Prerequisites

- python 3.12
- PowerShell and permission to create a local virtual environment
- Ollama installed and running
- Ollama model `mxbai-embed-large`
- ChromaDB python runtime installed from this project's dependencies
- Either a safe local Chroma PersistentClient directory or an approved Chroma HTTP service
- Writable working directory and Chroma persistence location

## 2. Install

```powershell
cd <extracted-folder>\sdlc-rag
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[test]"
Copy-Item .env.example .env
```

Do not weaken machine-wide PowerShell policy. Use the organisation-approved activation approach if script activation is restricted.

## 3. Verify Ollama

```powershell
ollama --version
ollama list
```

If the model is absent:

```powershell
ollama pull mxbai-embed-large
```

## 4. Configure `.env`

Recommended isolated first build:

```text
DEFAULT_APPLICATION=digital_withdrawal
CHROMA_MODE=persistent
CHROMA_PATH=C:\AI\SEL_SDLC_RAG\chroma_data
CHROMA_HOST=192.168.29.237
CHROMA_PORT=8000
OLLAMA_URL=http://192.168.29.237:11434
EMBEDDING_MODEL=mxbai-embed-large
EMBEDDING_DIMENSION=1024
CHUNK_SIZE=900
CHUNK_OVERLAP=140
```

For an existing approved Chroma service, set `CHROMA_MODE=http` and configure host/port instead. Do not point a first prototype build at an unknown/shared persistence directory.

## 5. Pre-ingestion validation

```powershell
uv run -m rag.cli validate
uv run -m rag.cli policy --all-agents
uv run -m rag.cli health
uv run -m rag.cli collections
uv run -m pytest -q
```

Expected validation baseline:

- application `DIGITAL_WITHDRAWAL`
- version `release-baseline-2026-09-26`
- scope/collection `digital_withdrawal`
- 13 enabled curated documents
- retrieval policies for SDLC-01 through SDLC-05
- profile ingestion disabled
- change-request baseline ingestion disabled
- test suite passes
- health check returns 1024-dimensional Ollama embedding and successful Chroma connectivity

Capture the output of `collections` before ingestion so existing DORA, Architecture Lifecycle or other collections can be compared afterward.

## 6. Build the RAG

```powershell
uv run -m rag.cli ingest
```

With the shipped corpus and default 900/140 chunking, the first clean build is expected to report:

```text
documents = 13
updated   = 13
unchanged = 0
chunks    = 220
```

Run ingestion again without changing any source:

```powershell
uv run -m rag.cli ingest
```

Expected second run:

```text
documents = 13
updated   = 0
unchanged = 13
```

This proves hash-based idempotency and prevents duplicate ingestion.

## 7. Inspect and verify

```powershell
uv run -m rag.cli inspect
uv run -m rag.cli collections
uv run -m rag.cli smoke --all-agents
```

`inspect` should show exactly 13 unique documents and, with unchanged defaults, 220 chunks. All stored application metadata should resolve to `DIGITAL_WITHDRAWAL` / `digital_withdrawal`.

Example agent query:

```powershell
uv run -m rag.cli query --agent SDLC-04 --query "What is the current SQLite persistence and audit design?" --top-k 5
```

Each evidence object should include document/chunk identity, category, retrieved text, distance/relevance, canonicality, section/heading path, source provenance, application scope, and policy indicators such as `policy_priority` and `retrieval_policy_agent`.

## 8. Agent retrieval policy verification

Inspect the runtime-loaded policy:

```powershell
uv run -m rag.cli policy --agent SDLC-01
uv run -m rag.cli policy --agent SDLC-02
uv run -m rag.cli policy --agent SDLC-03
uv run -m rag.cli policy --agent SDLC-04
uv run -m rag.cli policy --agent SDLC-05
```

The runtime must use `agent_retrieval_matrix.csv`; the matrix is not documentation-only. Manifest `consumer_agents` remains the hard allow-list, while matrix priority documents/categories influence candidate selection and ranking.

## 9. Beneficiary Nomination proving query

Use the change concept only as the semantic query/direct CR context; it must not exist as baseline corpus content:

```powershell
uv run -m rag.cli query --agent SDLC-04 --query "What current persistence and API structures are relevant to adding a member beneficiary?" --top-k 5
```

Pass behavior: current-state evidence is returned for persistence/data model, API/interface patterns, security/tenancy, audit, business rules and architecture constraints. The RAG must not state that a beneficiary table/API/UI already exists or pre-decide the To-Be design.

## 10. Collection isolation

Run `uv run -m rag.cli collections` before and after ingestion. Only the target `digital_withdrawal` collection should be added/updated. Existing unrelated collections must remain unchanged.

## 11. Controlled refresh and rebuild

For a normal approved source refresh: update the curated document, update its manifest SHA-256, run `validate`, then `ingest`. Only the changed document is re-embedded/upserted; stale chunks for that document are removed after the new set is successfully upserted.

Full rebuild is deliberately protected:

```powershell
uv run -m rag.cli rebuild --confirm-collection digital_withdrawal
```

Never run a rebuild until `.env` and the target collection are confirmed.

## 12. Logical export/import (optional portability path)

Export:

```powershell
uv run -m rag.cli export --file digital_withdrawal_export.json
```

Transfer the JSON and adjacent `.sha256` together. The export includes chunk IDs, text, metadata, embeddings, application/version/scope, embedding model/dimension, profile/manifest checksums and a records checksum.

Import to a compatible environment:

```powershell
uv run -m rag.cli import --file digital_withdrawal_export.json
```

For deliberate replacement:

```powershell
uv run -m rag.cli import --file digital_withdrawal_export.json --replace --confirm-collection digital_withdrawal
```

The target environment still requires the same `mxbai-embed-large` model for future query embeddings. Raw Chroma persistence-directory copying should be treated only as a same-version convenience with services stopped, backups taken and compatibility established.
