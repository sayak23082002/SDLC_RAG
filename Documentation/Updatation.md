### Phase 1: Physical Collection Partitioning & Deterministic Chunk Indexing (Requirement #2)

Currently, `ingestion.py` dumps all chunks into a single `digital_withdrawal` collection and relies on Chroma `$and` metadata filtering.

**Low-Level Decisions:**

1. **Physical Collection Partitioning by `(rag_scope_id, knowledge_category)`:**
* Instead of one monolithic collection, partition collections physically by category: `{rag_scope_id}__{knowledge_category}` (e.g., `digital_withdrawal__solution_design`, `digital_withdrawal__security`, `digital_withdrawal__architecture`).
* **Why Category Partitioning beats Agent Partitioning:** Look at `agent_retrieval_matrix.csv`—`DW-SDD-001` and `DW-KB-001..012` are shared across 3 to 5 agents (`SDLC-01` through `SDLC-05`). If you created one collection per Agent, you would duplicate vectors 4–5x across Chroma and make single-document flushing touch 5 collections. Partitioning by `knowledge_category` (or `module_id`) ensures **zero vector duplication**, keeps each HNSW graph small and dense, and lets `retrieve()` query only the collections mapped to that agent's allowed/priority categories, plus a lightweight SQLite/manifest registry lookup.
* *Note:* We will also maintain a lightweight **Collection Registry** (stored in a master metadata table or Chroma collection metadata) so `RAGService` knows exactly which physical category partitions exist for an `application_id`.


2. **Deterministic Hierarchical `chunk_id` Format:**
* Implement your approved format in `ingestion.py`:


```python
# Format: {application_id}:{rag_scope_id}:{module_or_category}:{document_id}:v{version}:c{chunk_index:04d}
doc_version = str(document.get("version") or document.get("content_sha256", "")[:8])
module_key = str(document.get("module_id") or document["knowledge_category"])
chunk_id = f"{context.application_id}:{context.rag_scope_id}:{module_key}:{document['document_id']}:v{doc_version}:c{index:04d}"

```




3. **Eliminate `_available_count()` & Lock HNSW to Cosine:**
* Delete `_available_count()` in `retrieval.py` so Chroma never performs an $O(N)$ metadata fetch before HNSW search.


* Set `"hnsw:space": "cosine"` on every collection created in `vectorstore.py` / `ingestion.py`.





---

### Phase 2: Targeted Document/Policy Expiration Flush, Replacement & Runtime Hot-Reload (Requirement #1)

When `POL-AUTH-V1` expires and is replaced by `POL-AUTH-V2` inside a shared `module_id` or `knowledge_category` cluster, you need surgical eviction and re-ingestion without touching the rest of the database, plus zero-downtime policy matrix reloading.

**Low-Level Decisions:**

1. **Manifest Schema Additions (`rag_metadata_schema.yaml` & `rag_ingestion_manifest.yaml`):**
* Support optional `version` (e.g., `"1.0"`, `"2.0"`), `module_id` (defaults to `knowledge_category` if omitted), `supersedes_document_ids: list[str]` (e.g., `["POL-AUTH-V1"]`), and `expires_at: str` (ISO-8601 UTC timestamp) in `recommended_fields`.




2. **Surgical Flush & Replace Function (`flush_and_reingest` in `ingestion.py`):**
* Create `flush_documents(pack, profile, target_document_ids: list[str], store=None)` and `replace_document(pack, profile, old_document_id: str | list[str], new_document_id: str, store=None, embedder=None)`:
1. Locate the target partition collection (`{rag_scope_id}__{knowledge_category}`) or scan active scope collections for `where={"document_id": {"$in": old_document_ids}}`.
2. Delete **only** the chunks belonging to `old_document_ids`.
3. Read, chunk, and embed **only** `new_document_id` from `rag_ingestion_manifest.yaml` and upsert its new `{app}:{scope}:{cat}:{new_doc_id}:v{ver}:c{idx:04d}` chunks into the partition collection.
4. Return a detailed delta audit report (`{"flushed_document_ids": [...], "flushed_chunks": X, "ingested_document_id": ..., "ingested_chunks": Y}`).


* Also enhance standard `ingest()` so if a new document declares `supersedes_document_ids: ["POL-AUTH-V1"]` or if a previous `document_id` is removed from the manifest, its old chunks are automatically purged.


3. **Hot-Reload Mechanism in `ApplicationRAGRuntime` (`runtime.py`) & `AgentRetrievalPolicyService` (`policy.py`):**
* Track `mtime_ns` and SHA256 digest of `agent_retrieval_matrix.csv`, `rag_ingestion_manifest.yaml`, and `application_profile.yaml` inside `ApplicationRAGRuntime`.


* Add `runtime.reload_if_changed() -> bool` and `runtime.force_reload() -> dict`:
* Uses a `threading.RLock()` to atomically swap `self.context`, `self.manifest`, `self.documents`, and `self.rag_service.policy_service` in memory when `agent_retrieval_matrix.csv` or `rag_ingestion_manifest.yaml` changes on disk, without dropping active requests or restarting the Python worker.




4. **CLI & FastAPI Admin Endpoint Exposure:**
* **CLI (`cli.py`):** Add `flush-doc` and `replace-doc` commands (e.g., `python -m ... cli replace-doc --application digital_withdrawal --old-doc DW-KB-004 --new-doc DW-KB-004-V2`).


* **API (`api.py`):** Create a clean FastAPI router (`APIRouter(prefix="/v1/rag")`) exposing:
* `POST /v1/rag/documents/replace` (surgical flush of expired `old_document_ids` + ingest of `new_document_ids` + automatic runtime policy hot-reload).
* `DELETE /v1/rag/documents/{document_id}` (surgical flush of an expired document).
* `POST /v1/rag/runtime/reload` (explicit hot-reload of `agent_retrieval_matrix.csv` and manifest).
* `POST /v1/rag/retrieve` (production retrieval endpoint).





---

### Phase 3: Production Retrieval Engine Upgrades (`chunking.py`, `embeddings.py`, `retrieval.py`)

Fixing the remaining production readiness gaps identified in our first review:

1. **Code-Fence & Table-Aware Chunking (`chunking.py`):**
* Track markdown code fences (````` or `~~~`) so `# comments` inside Python/Bash/YAML blocks are never mistaken for markdown headings.


* Keep contiguous markdown pipe tables (`|...|`) together when possible, and snap chunk overlap slices (`-overlap`) to whitespace boundaries so words are never cut in half.




2. **Contextualized Embeddings & Connection Pooling (`embeddings.py` & `ingestion.py`):**
* Prepend hierarchical provenance before embedding: `f"Title: {document['title']} | Category: {document['knowledge_category']} | Section: {heading_path}\n\n{body}"` while storing clean `body` in Chroma `documents`.


* Replace bare `requests.post` with a persistent `httpx.Client` (connection pooling + exponential backoff retry + micro-batching of 32 texts per `/api/embed` call + `@lru_cache` for repeated query vectors).




3. **Hybrid Scoring (Dense + Lexical BM25 + Agent Policy Priority) & Relevance Cutoff (`retrieval.py`):**
* Enforce `max_cosine_distance` cutoff so irrelevant chunks are dropped before policy bonuses are applied.


* Combine Dense Cosine similarity, lightweight in-memory Lexical token overlap/BM25 score (for exact SDLC identifiers like `AG-04`, `DW-KB-007`, `SQLite WAL`), and Agent Policy Priority (`priority_document_ids` + `canonicality`).





---

### Phase 4: Production RAG Evaluation Pipeline (`eval.py` & Eval Dataset Specification) (Requirement #3)

We will create a dedicated `eval.py` module (and wire `eval` into `cli.py` and `api.py`) that computes **MRR**, **nDCG@K**, **Recall@K**, and **Precision@K** with graded relevance (0–3) and agent-policy verification.

**1. Mathematical Formulations Implemented in `eval.py`:**

* **Binary Relevance Indicator ($r_i \in \{0, 1\}$ at rank $i \in \{1..K\}$):** $r_i = 1$ if retrieved chunk $i$ matches a ground-truth target with `grade >= 1`, else $0$. (Deduplicated by target so hitting 3 chunks from the same target section doesn't artificially inflate Recall@K above 1.0).
* **Precision@K:**

$$\text{Precision}@K = \frac{1}{K} \sum_{i=1}^{K} r_i$$


* **Recall@K:** Let $R_{\text{total}}$ be the total number of relevant ground-truth targets (`grade >= 1`) defined for the query:

$$\text{Recall}@K = \frac{\text{Unique Relevant Targets Hit in Top } K}{R_{\text{total}}}$$


* **MRR (Mean Reciprocal Rank @ K):** Let $i^*$ be the 1-based rank of the *first* relevant target (`grade >= 1`) in the top $K$ results ($\text{RR} = 0$ if none found):

$$\text{MRR}@K = \frac{1}{\vert{}Q\vert{}} \sum_{q=1}^{\vert{}Q\vert{}} \frac{1}{i^*_q}$$


* **nDCG@K (Normalized Discounted Cumulative Gain with Graded Relevance $g_i \in \{0, 1, 2, 3\}$):**

$$\text{DCG}@K = \sum_{i=1}^{K} \frac{2^{g_i} - 1}{\log_2(i + 1)}, \qquad \text{IDCG}@K = \sum_{i=1}^{\min(K, \vert{}G\vert{})} \frac{2^{g^*_i} - 1}{\log_2(i + 1)}, \qquad \text{nDCG}@K = \frac{\text{DCG}@K}{\text{IDCG}@K}$$



where $g^*_1 \ge g^*_2 \ge \dots$ are the ground-truth grades sorted in descending order.
* **Policy Priority Hit Rate & Access Compliance Rate (Agent-Specific Metrics):**
* **Policy Priority Hit Rate@K:** Fraction of top-$K$ results coming from `policy.priority_document_ids`.


* **Scope/Access Violation Count:** Asserts `0` unauthorized documents leaked to `agent_id`.





**2. Evaluation Dataset Schema (`eval_dataset.json` / `.yaml`):**
You will be able to author mock or real test cases using this clean JSON/YAML structure:

```json
{
  "dataset_version": "1.0",
  "application_id": "DIGITAL_WITHDRAWAL",
  "rag_scope_id": "digital_withdrawal",
  "default_top_k": 5,
  "test_cases": [
    {
      "test_id": "EVAL-SDLC04-001",
      "agent_id": "SDLC-04",
      "query": "How are SQLite WAL persistence and hash-chained audit events handled in the Withdrawal API?",
      "top_k": 5,
      "expected_targets": [
        {
          "document_id": "DW-KB-006",
          "heading_path": "Persistence",
          "grade": 3,
          "must_contain": ["WAL", "SQLite"]
        },
        {
          "document_id": "DW-SDD-001",
          "heading_path": "Architecture",
          "grade": 2
        }
      ]
    }
  ]
}

```

* **Grading rubric (0–3):**
* `3`: Primary authoritative source in `agent_retrieval_matrix.csv` (`priority_rag_documents`) that directly answers the query.
* `2`: Relevant priority document or canonical curated section providing supporting architectural context.
* `1`: Permitted non-priority document that partially answers the query.
* `0`: Any unmatched chunk (implicit default).



---