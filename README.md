# SEL SDLC Framework - Generic Application-Scoped Chroma RAG

Release 1 consolidated build. This package is a standalone Python 3.12 RAG subsystem for the SEL-based SDLC framework. It has no runtime dependency on the earlier ZIP16 SDLC implementation. Digital Withdrawal is the first onboarded application; application-specific knowledge, profile and retrieval policy remain outside the generic `rag/` modules.

## Architecture

The runtime follows this separation:

```text
Curated application artefacts
        |
        v
Application Profile + Ingestion Manifest + Metadata Schema
        |
        v
Section-aware chunking -> metadata/provenance -> Ollama embeddings
        |
        v
One application-scoped Chroma collection
        |
        +-- hard application boundary: application_id + rag_scope_id
        +-- hard agent allow-list: manifest consumer_agents -> scalar Chroma flags
        +-- external agent retrieval policy: agent_retrieval_matrix.csv
        +-- semantic similarity + priority/canonicality ranking
        |
        v
Structured evidence contract returned to SDLC-01..SDLC-05
```

There is one shared application RAG, not one RAG per SDLC agent.

## Authoritative agent roles

| Agent | Role | Direct run input |
|---|---|---|
| SDLC-01 | Source Intake | Change Request / CRD |
| SDLC-02 | Requirements & User Stories | Approved SDLC-01 output |
| SDLC-03 | Solution Architecture | Approved SDLC-02 output |
| SDLC-04 | Backend / API Design | Approved SDLC-03 output |
| SDLC-05 | Frontend / Component Design | Approved SDLC-03 output |

Run-specific inputs are never added to the permanent baseline RAG merely because an agent consumes them.

## Runtime policy enforcement

Two external controls work together:

1. `rag_ingestion_manifest.yaml` defines which agents may consume each curated document through `consumer_agents`. During ingestion, each chunk retains the JSON list and also receives Chroma-compatible scalar flags such as `consumer_sdlc_04=true`. These flags are included in the Chroma `where` filter before semantic search.
2. `agent_retrieval_matrix.csv` defines each agent's priority documents, knowledge need and retrieval goal. The runtime loads and validates this matrix. Priority documents receive an explicit ranking preference without becoming an exclusive allow-list.

This means `application_id/rag_scope_id` answers **which application**, `consumer_agents` answers **which evidence an agent may use**, and the retrieval matrix answers **which permitted evidence should be preferred for that agent**.

## Quick start - Windows / PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[test]"
Copy-Item .env.example .env
# Review .env
ollama list
python -m rag.cli validate
python -m rag.cli policy --all-agents
python -m rag.cli health
python -m rag.cli collections
python -m pytest -q
python -m rag.cli ingest
python -m rag.cli ingest
python -m rag.cli inspect
python -m rag.cli smoke --all-agents
```

The default `.env.example` selects `digital_withdrawal` as the first onboarded application. The CLI can target another onboarded application with `--application <name>` or by changing `DEFAULT_APPLICATION`.

## First application baseline

- Application ID: `DIGITAL_WITHDRAWAL`
- Application version: `release-baseline-2026-09-26`
- RAG scope: `digital_withdrawal`
- Chroma collection: `digital_withdrawal`
- Curated enabled documents: 13
- Default chunking: 900 characters / 140 overlap
- Expected chunks with the shipped corpus/defaults: 220
- Embedding provider: Ollama
- Embedding model: `mxbai-embed-large`
- Required dimension: 1024

## Generic Python integration

Preferred orchestrator facade:

```python
from rag.runtime import ApplicationRAGRuntime

runtime = ApplicationRAGRuntime("applications/digital_withdrawal")
context = runtime.context  # resolve once, share across SDLC-01..05

evidence = runtime.retrieve(
    agent_id="SDLC-04",
    query="What current persistence and API structures are relevant to this change?",
    top_k=5,
)
```

The calling agent does not parse the Application Profile and does not need to know Chroma internals.

## Safety

- Only manifest-enabled curated Markdown documents are ingested.
- The raw application repository is never crawled by the generic ingestion code.
- The Application Profile is deterministic runtime context and is not embedded into the semantic baseline.
- Change Requests remain run-specific inputs.
- Rebuild and replace-import operations require explicit collection confirmation.
- Existing unrelated Chroma collections are never enumerated for deletion and are never modified by ingestion.

See `RUNBOOK.md`, `ARCHITECTURE_COMPLIANCE.md` and `VALIDATION_REPORT.md` before AVD installation.
