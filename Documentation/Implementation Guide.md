Below is the exact file-by-file surgical edit guide for your existing files, followed by the implementation for the two new modules (`eval.py` and `api.py`) and the evaluation dataset schema guide.

---

## Part 1: Surgical Changes to Existing Files

### 1. `config.py`

**Why:** Add settings for micro-batching, HTTP timeouts/retries, cosine distance cutoff, lexical hybrid weight, and physical partition mode.

* **Location:** Inside `class Settings:` (after `curated_bonus: float = 0.01`)


* **Add fields:**

```python
    embedding_batch_size: int = 32
    embedding_timeout_sec: float = 60.0
    embedding_max_retries: int = 3
    max_cosine_distance: float = 0.65
    lexical_weight: float = 0.15
    partition_by_category: bool = True

```

* **Location:** Inside `Settings.from_env(cls)` return block (after `curated_bonus=...`)


* **Add mappings:**

```python
            embedding_batch_size=int(env("EMBEDDING_BATCH_SIZE", 32)),
            embedding_timeout_sec=float(env("EMBEDDING_TIMEOUT_SEC", 60.0)),
            embedding_max_retries=int(env("EMBEDDING_MAX_RETRIES", 3)),
            max_cosine_distance=float(env("MAX_COSINE_DISTANCE", 0.65)),
            lexical_weight=float(env("LEXICAL_WEIGHT", 0.15)),
            partition_by_category=env("PARTITION_BY_CATEGORY", "true").strip().lower() in ("true", "1", "yes"),

```

---

### 2. `rag_metadata_schema.yaml`

**Why:** Allow version tracking, logical module clustering, expiration timestamps, and document supersession in manifests.

* **Location:** Under `recommended_fields:` (after `enabled:`)


* **Add block:**

```yaml
  version:
    type: string
    default: "1.0"
  module_id:
    type: string
  expires_at:
    type: string
  supersedes_document_ids:
    type: array[string]

```

---

### 3. `chunking.py`

**Why:** Prevent `# comments` inside fenced code blocks (````` or `~~~`) from corrupting `heading_stack`, and snap chunk overlap to word boundaries so words aren't cut in half.

* **Location 1:** Top of file, right below `_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")`


* **Add regex:**

```python
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")

```

* **Location 2:** Inside `chunks()`, replace the `for line in text.splitlines(keepends=True):` loop


* **Replace with:**

```python
    in_fence = False
    fence_marker = ""

    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        fence_match = _FENCE.match(stripped)
        if fence_match:
            marker = fence_match.group(1)[0]
            if not in_fence:
                in_fence = True
                fence_marker = marker
            elif marker == fence_marker and len(fence_match.group(1)) >= 3:
                in_fence = False
                fence_marker = ""

        match = _HEADING.match(stripped) if not in_fence else None
        if match:
            if buffer:
                sections.append((current_path, "".join(buffer)))
                buffer = []
            level = len(match.group(1))
            title = match.group(2).strip()
            heading_stack = heading_stack[: level - 1]
            while len(heading_stack) < level - 1:
                heading_stack.append("(untitled)")
            heading_stack.append(title)
            current_path = " > ".join(heading_stack)
        buffer.append(line)

```

* **Location 3:** Inside `chunks()`, add a helper right before `result: list[tuple[str, str]] = []` and replace `part = part[-overlap:] if overlap else ""` (appears twice in the loop):


* **Add helper & replace both occurrences:**

```python
    def _snap_overlap(text_part: str, max_overlap: int) -> str:
        if not max_overlap or not text_part:
            return ""
        raw = text_part[-max_overlap:]
        idx = raw.find(" ")
        return raw[idx + 1 :] if 0 <= idx < len(raw) - 1 else raw

```

*(Then replace both lines of `part = part[-overlap:] if overlap else ""` with `part = _snap_overlap(part, overlap)`).*

---

### 4. `embeddings.py`

**Why:** Replace ephemeral `requests.post` with a persistent `httpx.Client` connection pool, add exponential backoff retries, add micro-batching (`embedding_batch_size`), and add an LRU cache for single-query embeddings.

* **Location 1:** Replace `import requests` at the top of `embeddings.py`


* **Replace with:**

```python
from functools import lru_cache
import time
import httpx

```

* **Location 2:** Inside `class OllamaEmbeddings:`, replace `__init__` and `embed`


* **Replace with:**

```python
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or Settings.from_env()
        self.url = self.settings.ollama_url
        self.model = self.settings.embedding_model
        self.dimension = self.settings.embedding_dimension
        self._client = httpx.Client(
            base_url=self.url,
            timeout=httpx.Timeout(connect=5.0, read=self.settings.embedding_timeout_sec, write=10.0, pool=5.0),
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )
        self._cached_single = lru_cache(maxsize=512)(self._embed_single)

    def _post_batch(self, batch: list[str]) -> list[list[float]]:
        last_exc: Exception | None = None
        for attempt in range(self.settings.embedding_max_retries):
            try:
                response = self._client.post("/api/embed", json={"model": self.model, "input": batch})
                if response.status_code in {429, 502, 503, 504}:
                    raise httpx.HTTPStatusError("Transient Ollama HTTP error", request=response.request, response=response)
                response.raise_for_status()
                vectors = response.json().get("embeddings")
                if not isinstance(vectors, list) or len(vectors) != len(batch) or any(len(v) != self.dimension for v in vectors):
                    raise ValueError(f"Embedding count/dimension mismatch; expected {len(batch)}x{self.dimension}")
                return vectors
            except (httpx.RequestError, httpx.HTTPStatusError) as exc:
                last_exc = exc
                if attempt < self.settings.embedding_max_retries - 1:
                    time.sleep(min(0.5 * (2 ** attempt), 5.0))
        raise RuntimeError(f"Ollama embedding failed after {self.settings.embedding_max_retries} attempts") from last_exc

    def _embed_single(self, text: str) -> tuple[float, ...]:
        return tuple(self._post_batch([text])[0])

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if len(texts) == 1:
            return [list(self._cached_single(texts[0].strip()))]
        batch_size = max(1, self.settings.embedding_batch_size)
        all_vectors: list[list[float]] = []
        for i in range(0, len(texts), batch_size):
            all_vectors.extend(self._post_batch(texts[i : i + batch_size]))
        return all_vectors

```

---

### 5. `vectorstore.py`

**Why:** Add deterministic physical partition naming (`{rag_scope_id}__{knowledge_category}`), enforce `"hnsw:space": "cosine"` on every collection, and provide a partition discovery helper.

* **Location 1:** Top of `vectorstore.py`, add `import re` and a partition name helper before `class VectorStore`:

```python
import re

def partition_collection_name(base_collection: str, category: str | None = None, partitioned: bool = True) -> str:
    if not partitioned or not category:
        return base_collection
    slug = re.sub(r"[^a-z0-9]+", "_", category.strip().lower()).strip("_")
    return f"{base_collection}__{slug}"

```

* **Location 2:** Inside `ChromaStore.collection()`, enforce cosine space and add `list_scope_collections()`:


* **Replace `collection()` method and add `list_scope_collections()`:**

```python
    def collection(self, name: str, create: bool = True, metadata: dict[str, Any] | None = None):
        if create:
            merged_meta = {"hnsw:space": "cosine"}
            if metadata:
                merged_meta.update(metadata)
            col = self.client.get_or_create_collection(name=name, metadata=merged_meta)
            # Verify existing collection has matching embedding model/dimension if already populated
            existing_meta = getattr(col, "metadata", None) or {}
            if metadata:
                for key in ("embedding_model", "embedding_dimension"):
                    if key in metadata and key in existing_meta and existing_meta[key] != metadata[key]:
                        raise ValueError(
                            f"Collection {name!r} {key} mismatch: existing={existing_meta[key]!r}, requested={metadata[key]!r}"
                        )
            return col
        return self.client.get_collection(name=name)

    def list_scope_collections(self, base_collection: str) -> list[str]:
        prefix = f"{base_collection}__"
        names: list[str] = []
        for item in self.client.list_collections():
            col_name = getattr(item, "name", str(item))
            if col_name == base_collection or col_name.startswith(prefix):
                names.append(col_name)
        return sorted(names)

```

---

### 6. `validation.py`

**Why:** Enforce optional `expires_at` checks so expired documents cannot be newly ingested unless disabled or replaced.

* **Location:** Inside `validate_pack()`, inside `for document in manifest.get("documents", []):` right after `if not document.get("enabled", True): continue`:


* **Add expiration check:**

```python
        expires_at = document.get("expires_at")
        if expires_at:
            from datetime import datetime, timezone
            exp_dt = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) >= exp_dt:
                raise ValueError(
                    f"{document.get('document_id')}: document expired at {expires_at}; flush or replace with a new version"
                )

```

---

### 7. `ingestion.py`

**Why:**

1. Implement physical category partitioning (`partition_collection_name`).


2. Implement your hierarchical chunk ID: `{application_id}:{rag_scope_id}:{module_or_category}:{document_id}:v{version}:c{chunk_index:04d}`.


3. Prepend `Title | Category | Section` to the text sent to `embedder.embed()` while keeping raw `body` in `documents`.


4. Add automatic supersession/orphan pruning and surgical `flush_documents()` + `replace_document()` functions.



* **Location 1:** Update imports at top of `ingestion.py`:



```python
from .vectorstore import ChromaStore, partition_collection_name

```

* **Location 2:** Inside `_collection_metadata()`, add `"hnsw:space": "cosine"`:



```python
        "hnsw:space": "cosine",

```

* **Location 3:** Add helper `_ingest_single_document()` right above `def ingest(...)`:



```python
def _build_chunk_id(context, document: dict[str, Any], index: int) -> str:
    module_key = str(document.get("module_id") or document["knowledge_category"]).strip()
    version = str(document.get("version") or document.get("content_sha256", "")[:8]).strip()
    return f"{context.application_id}:{context.rag_scope_id}:{module_key}:{document['document_id']}:v{version}:c{index:04d}"


def _ingest_single_document(pack: Path, context, manifest: dict[str, Any], document: dict[str, Any], store, embedder, settings: Settings) -> tuple[bool, int, str]:
    base_collection = context.collection_name or manifest["collection"]
    target_col_name = partition_collection_name(
        base_collection,
        document.get("module_id") or document["knowledge_category"],
        settings.partition_by_category,
    )
    meta_header = _collection_metadata(context, manifest, embedder, settings)
    meta_header["partition_category"] = str(document.get("module_id") or document["knowledge_category"])
    collection = store.collection(target_col_name, create=True, metadata=meta_header)

    # Flush any explicitly superseded document IDs in this partition first
    for old_id in document.get("supersedes_document_ids") or []:
        old_rows = collection.get(where={"document_id": old_id}, include=[])
        if old_rows.get("ids"):
            collection.delete(ids=list(old_rows["ids"]))

    existing = collection.get(where={"document_id": document["document_id"]}, include=["metadatas"])
    existing_ids = list(existing.get("ids") or [])
    existing_metas = list(existing.get("metadatas") or [])
    if existing_ids and all(m.get("content_sha256") == document["content_sha256"] for m in existing_metas):
        return False, 0, target_col_name

    source = Path(pack) / document["file"]
    text = source.read_text(encoding="utf-8-sig")
    parts = chunks(text, settings.chunk_size, settings.chunk_overlap)
    contextualized_inputs = [
        f"Title: {document['title']} | Category: {document['knowledge_category']} | Section: {heading_path}\n\n{body}"
        for heading_path, body in parts
    ]
    vectors = embedder.embed(contextualized_inputs)

    ids: list[str] = []
    metadatas: list[dict[str, Any]] = []
    texts: list[str] = []
    module_key = str(document.get("module_id") or document["knowledge_category"])
    doc_version = str(document.get("version") or document.get("content_sha256", "")[:8])

    for index, (heading_path, body) in enumerate(parts):
        chunk_id = _build_chunk_id(context, document, index)
        ids.append(chunk_id)
        texts.append(body)
        metadata = {
            key: value
            for key, value in document.items()
            if isinstance(value, (str, int, float, bool)) and key != "enabled"
        }
        metadata.update(
            application_id=context.application_id,
            application_version=context.application_version,
            rag_scope_id=context.rag_scope_id,
            module_id=module_key,
            version=doc_version,
            chunk_id=chunk_id,
            chunk_index=index,
            heading_path=heading_path,
            section=heading_path,
            source_path=document["file"],
            source_paths=json.dumps(document.get("source_paths", []), ensure_ascii=False),
            consumer_agents=json.dumps(document.get("consumer_agents", []), ensure_ascii=False),
            synthetic_only=bool(document.get("synthetic_only", True)),
            sensitivity=document.get("sensitivity", "unspecified"),
        )
        for agent in document.get("consumer_agents", []):
            metadata[consumer_metadata_key(agent)] = True
        metadatas.append(metadata)

    if ids:
        collection.upsert(ids=ids, documents=texts, embeddings=vectors, metadatas=metadatas)
    stale_ids = [item for item in existing_ids if item not in set(ids)]
    if stale_ids:
        collection.delete(ids=stale_ids)

    return True, len(ids), target_col_name

```

* **Location 4:** Replace the body of `ingest()` and append `flush_documents()` and `replace_document()` at the bottom of `ingestion.py`:



```python
def ingest(pack, profile, store=None, embedder=None, rebuild: bool = False, confirm_collection: str | None = None):
    context, manifest, documents = validate_pack(pack, profile)
    settings = Settings.from_env()
    store = store or ChromaStore(settings=settings)
    embedder = embedder or OllamaEmbeddings(settings=settings)
    base_collection = context.collection_name or manifest["collection"]

    if rebuild:
        if confirm_collection != base_collection:
            raise ValueError(f"Rebuild is destructive. Pass explicit confirmation for collection {base_collection!r}.")
        for col_name in store.list_scope_collections(base_collection):
            store.client.delete_collection(name=col_name)

    stats = {"documents": len(documents), "updated": 0, "unchanged": 0, "chunks": 0, "pruned_chunks": 0, "collections": []}
    touched_collections: set[str] = set()

    for document in documents:
        updated, count, col_name = _ingest_single_document(Path(pack), context, manifest, document, store, embedder, settings)
        touched_collections.add(col_name)
        if updated:
            stats["updated"] += 1
            stats["chunks"] += count
        else:
            stats["unchanged"] += 1

    # Prune orphan chunks from documents removed or disabled in manifest across all scope partitions
    active_doc_ids = {doc["document_id"] for doc in documents}
    for col_name in store.list_scope_collections(base_collection):
        col = store.collection(col_name, create=False)
        rows = col.get(
            where={"$and": [{"application_id": context.application_id}, {"rag_scope_id": context.rag_scope_id}]},
            include=["metadatas"],
        )
        orphan_ids = [
            cid for cid, meta in zip(rows.get("ids") or [], rows.get("metadatas") or [])
            if meta.get("document_id") not in active_doc_ids
        ]
        if orphan_ids:
            col.delete(ids=orphan_ids)
            stats["pruned_chunks"] += len(orphan_ids)

    stats["collections"] = sorted(touched_collections)
    return stats


def flush_documents(pack, profile, document_ids: list[str], store=None) -> dict[str, Any]:
    """Surgically flush specific expired/retired document_ids without touching other documents in the module cluster."""
    from .profile import ProfileService, load_yaml
    pack_path = Path(pack)
    manifest = load_yaml(pack_path / "manifests" / "rag_ingestion_manifest.yaml")
    context = ProfileService().load(profile, manifest)
    settings = Settings.from_env()
    store = store or ChromaStore(settings=settings)
    base_collection = context.collection_name or manifest["collection"]

    target_set = {d.strip() for d in document_ids if d.strip()}
    if not target_set:
        raise ValueError("document_ids to flush must not be empty")

    flushed_chunks = 0
    affected_collections: list[str] = []
    for col_name in store.list_scope_collections(base_collection):
        col = store.collection(col_name, create=False)
        rows = col.get(where={"document_id": {"$in": list(target_set)}}, include=[])
        ids_to_delete = list(rows.get("ids") or [])
        if ids_to_delete:
            col.delete(ids=ids_to_delete)
            flushed_chunks += len(ids_to_delete)
            affected_collections.append(col_name)

    return {
        "application_id": context.application_id,
        "flushed_document_ids": sorted(target_set),
        "flushed_chunks": flushed_chunks,
        "affected_collections": affected_collections,
    }


def replace_document(
    pack,
    profile,
    old_document_ids: list[str],
    new_document_ids: list[str],
    store=None,
    embedder=None,
) -> dict[str, Any]:
    """Flush expired document_ids (e.g. POL-AUTH-V1) and ingest only the replacement document_ids (e.g. POL-AUTH-V2)."""
    settings = Settings.from_env()
    store = store or ChromaStore(settings=settings)
    embedder = embedder or OllamaEmbeddings(settings=settings)

    flush_report = flush_documents(pack, profile, old_document_ids, store=store)
    context, manifest, documents = validate_pack(pack, profile)
    by_id = {doc["document_id"]: doc for doc in documents}

    missing = [doc_id for doc_id in new_document_ids if doc_id not in by_id]
    if missing:
        raise ValueError(f"Replacement document_ids not found or not enabled in manifest: {missing}")

    ingested_chunks = 0
    updated_docs: list[str] = []
    for doc_id in new_document_ids:
        _, count, _ = _ingest_single_document(Path(pack), context, manifest, by_id[doc_id], store, embedder, settings)
        ingested_chunks += count
        updated_docs.append(doc_id)

    return {
        **flush_report,
        "ingested_document_ids": updated_docs,
        "ingested_chunks": ingested_chunks,
    }

```

---

### 8. `retrieval.py`

**Why:**

1. Remove `_available_count()` and `col.count()` to eliminate the $O(N)$ metadata table scan.


2. Route queries only to the physical category collections allowed for `agent_id`.


3. Enforce `max_cosine_distance` cutoff and add lightweight Lexical/BM25-style token overlap scoring alongside policy priority bonuses.



* **Location 1:** Update imports at top of `retrieval.py`:



```python
import re
from .vectorstore import ChromaStore, partition_collection_name

```

* **Location 2:** Add lexical overlap helper above `class RAGService:`:



```python
_TOKEN_RE = re.compile(r"[a-z0-9_]{2,}")

def _lexical_overlap_score(query: str, text: str, heading_path: str) -> float:
    q_tokens = set(_TOKEN_RE.findall(query.lower()))
    if not q_tokens:
        return 0.0
    doc_tokens = set(_TOKEN_RE.findall(f"{heading_path} {text}".lower()))
    return len(q_tokens & doc_tokens) / len(q_tokens)

```

* **Location 3:** Inside `RAGService`, store `self._documents = documents or []` in `__init__` (right after `self.embedder = ...`), delete `_available_count()` completely, and update `_query()` and `retrieve()`:


* **Replace `_available_count`, `_query`, and `retrieve` with:**

```python
    def _allowed_collections(self, base_collection: str, agent_id: str) -> list[str]:
        if not self.settings.partition_by_category:
            return [base_collection]
        categories = {
            str(doc.get("module_id") or doc["knowledge_category"])
            for doc in self._documents
            if agent_id in doc.get("consumer_agents", [])
        }
        if not categories:
            return self.store.list_scope_collections(base_collection)
        existing = set(self.store.list_scope_collections(base_collection))
        targeted = [
            partition_collection_name(base_collection, cat, True)
            for cat in sorted(categories)
        ]
        matched = [c for c in targeted if c in existing]
        return matched if matched else ([base_collection] if base_collection in existing else [])

    def _query(self, collection, vector, where: dict[str, Any], n_results: int):
        try:
            response = collection.query(
                query_embeddings=[vector],
                n_results=n_results,
                where=where,
                include=["documents", "metadatas", "distances"],
            )
        except Exception:
            return []
        ids_list = (response.get("ids") or [[]])[0]
        docs_list = (response.get("documents") or [[]])[0]
        metas_list = (response.get("metadatas") or [[]])[0]
        dists_list = (response.get("distances") or [[]])[0]
        return [
            (id_, text, metadata, float(distance))
            for id_, text, metadata, distance in zip(ids_list, docs_list, metas_list, dists_list)
        ]

    def retrieve(self, application_context, agent_id: str, query: str, top_k: int = 5, collection: str | None = None):
        if top_k < 1:
            raise ValueError("top_k must be positive")
        if not query or not query.strip():
            raise ValueError("query must not be blank")

        policy = self.policy_service.get(agent_id)
        base_collection = collection or application_context.collection_name or application_context.rag_scope_id
        target_collections = self._allowed_collections(base_collection, agent_id)
        if not target_collections:
            return []

        base_where = {
            "$and": [
                {"application_id": application_context.application_id},
                {"rag_scope_id": application_context.rag_scope_id},
                {consumer_metadata_key(agent_id): True},
            ]
        }
        vector = self.embedder.embed([query])[0]
        pool = max(top_k * self.settings.retrieval_candidate_multiplier, self.settings.retrieval_min_candidates)

        candidates: dict[str, tuple[str, str, dict[str, Any], float]] = {}
        for col_name in target_collections:
            col = self.store.collection(col_name, create=False)
            for row in self._query(col, vector, base_where, pool):
                if row[3] <= self.settings.max_cosine_distance:
                    existing = candidates.get(row[0])
                    if existing is None or row[3] < existing[3]:
                        candidates[row[0]] = row

            if policy.priority_document_ids:
                priority_where = {
                    "$and": base_where["$and"] + [
                        {"document_id": {"$in": list(policy.priority_document_ids)}}
                    ]
                }
                for row in self._query(col, vector, priority_where, pool):
                    if row[3] <= self.settings.max_cosine_distance:
                        existing = candidates.get(row[0])
                        if existing is None or row[3] < existing[3]:
                            candidates[row[0]] = row

        priority_index = {document_id: index for index, document_id in enumerate(policy.priority_document_ids)}
        evidence = []
        for id_, text, metadata, distance in candidates.values():
            allowed_agents = json.loads(metadata.get("consumer_agents", "[]"))
            if agent_id not in allowed_agents:
                continue
            if metadata.get("application_id") != application_context.application_id:
                continue
            if metadata.get("rag_scope_id") != application_context.rag_scope_id:
                continue

            document_id = metadata["document_id"]
            priority = document_id in priority_index
            canonicality = metadata.get("canonicality", "")
            heading_path = metadata.get("heading_path", "")
            lexical_score = _lexical_overlap_score(query, text, heading_path)

            bonus = self.settings.policy_priority_bonus if priority else 0.0
            if canonicality == "canonical_curated":
                bonus += self.settings.canonical_curated_bonus
            elif canonicality == "curated":
                bonus += self.settings.curated_bonus
            bonus += self.settings.lexical_weight * lexical_score

            adjusted_distance = distance - bonus
            relevance_score = round(max(0.0, min(1.0, (1.0 - distance) + bonus)), 4)

            evidence.append(
                {
                    "document_id": document_id,
                    "chunk_id": metadata.get("chunk_id", id_),
                    "title": metadata["title"],
                    "knowledge_category": metadata["knowledge_category"],
                    "module_id": metadata.get("module_id", metadata["knowledge_category"]),
                    "version": metadata.get("version", "1.0"),
                    "retrieved_text": text,
                    "distance": distance,
                    "lexical_score": round(lexical_score, 4),
                    "relevance_score": relevance_score,
                    "canonicality": canonicality,
                    "section": metadata.get("section", ""),
                    "heading_path": heading_path,
                    "source_provenance": json.loads(metadata.get("source_paths", "[]")),
                    "source_path": metadata.get("source_path", ""),
                    "application_id": metadata["application_id"],
                    "application_version": metadata["application_version"],
                    "rag_scope_id": metadata["rag_scope_id"],
                    "policy_priority": priority,
                    "policy_rank": priority_index.get(document_id),
                    "retrieval_policy_agent": policy.agent_id,
                    "retrieval_goal": policy.retrieval_goal,
                    "_adjusted_distance": adjusted_distance,
                }
            )

        evidence.sort(
            key=lambda item: (
                item["_adjusted_distance"],
                item["policy_rank"] if item["policy_rank"] is not None else 10_000,
                item["distance"],
            )
        )
        result = evidence[:top_k]
        for item in result:
            item.pop("_adjusted_distance", None)
        return result

```

---

### 9. `runtime.py`

**Why:** Add thread-safe hot-reloading (`reload_if_changed()` and `force_reload()`) when `agent_retrieval_matrix.csv`, `rag_ingestion_manifest.yaml`, or `application_profile.yaml` are updated on disk after a policy expiration/replacement.

* **Location:** Replace `ApplicationRAGRuntime` in `runtime.py`:



```python
from pathlib import Path
import threading
from .retrieval import RAGService
from .validation import digest, validate_pack


class ApplicationRAGRuntime:
    def __init__(self, application_dir: str | Path, store=None, embedder=None):
        self.application_dir = Path(application_dir)
        self.profile_path = self.application_dir / "application_profile.yaml"
        self.pack_path = self.application_dir / "rag_ingestion_pack"
        self.manifest_path = self.pack_path / "manifests" / "rag_ingestion_manifest.yaml"
        self.policy_path = self.pack_path / "manifests" / "agent_retrieval_matrix.csv"
        self._store = store
        self._embedder = embedder
        self._lock = threading.RLock()
        self._state_signature = ""
        self.force_reload()

    def _compute_signature(self) -> str:
        parts = []
        for path in (self.profile_path, self.manifest_path, self.policy_path):
            if path.is_file():
                parts.append(f"{path.name}:{digest(path.read_bytes())}")
        return "|".join(parts)

    def force_reload(self) -> dict[str, object]:
        with self._lock:
            context, manifest, documents = validate_pack(self.pack_path, self.profile_path)
            rag_service = RAGService(
                store=self._store,
                embedder=self._embedder,
                policy_path=self.policy_path,
                documents=documents,
            )
            self.context = context
            self.manifest = manifest
            self.documents = documents
            self.rag_service = rag_service
            self._state_signature = self._compute_signature()
            return {
                "reloaded": True,
                "application_id": self.context.application_id,
                "enabled_documents": len(self.documents),
                "agents": [p.agent_id for p in self.rag_service.policy_service.all()],
                "signature": self._state_signature,
            }

    def reload_if_changed(self) -> bool:
        current_sig = self._compute_signature()
        if current_sig != self._state_signature:
            self.force_reload()
            return True
        return False

    def retrieve(self, agent_id: str, query: str, top_k: int = 5):
        self.reload_if_changed()
        with self._lock:
            return self.rag_service.retrieve(
                application_context=self.context,
                agent_id=agent_id,
                query=query,
                top_k=top_k,
                collection=self.context.collection_name,
            )

```

---

### 10. `portability.py`

**Why:** Support physical partition collections (`store.list_scope_collections(name)`) during `export_collection()` and `import_collection()`, and paginate `collection.get(limit=500, offset=...)` so memory doesn't blow up.

* **Location 1:** Inside `export_collection()`, replace the `collection = store.collection(...)` through `entries.append(...)` block:



```python
    entries = []
    for col_name in store.list_scope_collections(name):
        collection = store.collection(col_name, create=False)
        offset = 0
        while True:
            rows = collection.get(limit=500, offset=offset, include=["documents", "metadatas", "embeddings"])
            batch_ids = rows.get("ids") or []
            if not batch_ids:
                break
            for index, id_ in enumerate(batch_ids):
                entries.append(
                    {
                        "id": id_,
                        "partition_collection": col_name,
                        "document": rows["documents"][index],
                        "metadata": rows["metadatas"][index],
                        "embedding": [round(float(x), 7) for x in _embedding_to_list(rows["embeddings"][index])],
                    }
                )
            offset += len(batch_ids)

```

* **Location 2:** Inside `import_collection()`, replace the `if replace:` deletion and `collection_obj = store.collection(...)` upsert loop:



```python
    if replace:
        if confirm_collection != name:
            raise ValueError(f"Replace import is destructive. Explicitly confirm collection {name!r}.")
        for col_name in store.list_scope_collections(name):
            store.client.delete_collection(name=col_name)

    base_meta = {
        key: value for key, value in build.items()
        if key in {"application_id", "application_version", "rag_scope_id", "embedding_model", "embedding_dimension"}
        and isinstance(value, (str, int, float, bool))
    }
    base_meta["managed_by"] = "sel-sdlc-rag"
    base_meta["hnsw:space"] = "cosine"

    records = payload.get("records") or []
    by_partition: dict[str, list[dict]] = {}
    for row in records:
        part_name = row.get("partition_collection") or name
        by_partition.setdefault(part_name, []).append(row)

    for part_name, part_records in by_partition.items():
        collection_obj = store.collection(part_name, create=True, metadata=base_meta)
        for offset in range(0, len(part_records), 100):
            batch = part_records[offset : offset + 100]
            collection_obj.upsert(
                ids=[row["id"] for row in batch],
                documents=[row["document"] for row in batch],
                metadatas=[row["metadata"] for row in batch],
                embeddings=[row["embedding"] for row in batch],
            )
    return len(records)

```

---

### 11. `cli.py`

**Why:** Expose `flush-doc`, `replace-doc`, and `eval` on the CLI, and update `inspect` to aggregate across partitioned collections.

* **Location 1:** Update imports from `.core` (or directly from submodules) at top of `cli.py`:



```python
from .ingestion import flush_documents, replace_document
from .eval import evaluate_rag_dataset

```

*(Also export `flush_documents`, `replace_document`, and `evaluate_rag_dataset` in your `__init__.py` / `core.py`).*

* **Location 2:** Inside `main()`, update `choices=[...]` and add CLI flags:



```python
    parser.add_argument(
        "command",
        choices=[
            "validate", "health", "collections", "policy", "ingest", "rebuild",
            "flush-doc", "replace-doc", "query", "inspect", "export", "import", "smoke", "eval",
        ],
    )
    parser.add_argument("--old-docs", help="Comma-separated document_ids to flush/replace")
    parser.add_argument("--new-docs", help="Comma-separated replacement document_ids to ingest")
    parser.add_argument("--eval-file", default="eval_dataset.json", help="Path to RAG evaluation dataset JSON/YAML")

```

* **Location 3:** Inside `main()`, update `if args.command == "inspect":` to aggregate across partition collections, and add handlers for `flush-doc`, `replace-doc`, and `eval`:



```python
    if args.command == "inspect":
        partition_names = store.list_scope_collections(collection_name)
        metas = []
        total_chunks = 0
        for p_name in partition_names:
            col = store.collection(p_name, create=False)
            total_chunks += col.count()
            rows = col.get(include=["metadatas"])
            metas.extend(rows.get("metadatas") or [])
        payload = {
            "base_collection": collection_name,
            "partitions": partition_names,
            "chunks": total_chunks,
            "documents": len({meta.get("document_id") for meta in metas}),
            "applications": sorted({meta.get("application_id") for meta in metas}),
            "rag_scopes": sorted({meta.get("rag_scope_id") for meta in metas}),
            "application_versions": sorted({meta.get("application_version") for meta in metas}),
            "knowledge_categories": sorted({meta.get("knowledge_category") for meta in metas}),
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return

    if args.command == "flush-doc":
        old_docs = [x.strip() for x in (args.old_docs or "").split(",") if x.strip()]
        print(json.dumps(flush_documents(pack, profile, old_docs, store=store), indent=2))
        return

    if args.command == "replace-doc":
        old_docs = [x.strip() for x in (args.old_docs or "").split(",") if x.strip()]
        new_docs = [x.strip() for x in (args.new_docs or "").split(",") if x.strip()]
        print(json.dumps(replace_document(pack, profile, old_docs, new_docs, store=store), indent=2))
        return

    if args.command == "eval":
        service = _service(store, matrix, documents)
        report = evaluate_rag_dataset(service, context, args.eval_file, collection=collection_name)
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return

```

---

## Part 2: New Modules to Create

### 12. Create `eval.py` (Production RAG Evaluation Engine)

Create `eval.py` in the same package directory to compute **MRR@K**, **nDCG@K** (with graded relevance 0–3), **Recall@K**, **Precision@K**, and **Agent Policy Priority Hit Rate**:

```python
"""Production RAG evaluation pipeline: MRR@K, nDCG@K, Recall@K, Precision@K, and Policy Compliance."""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import yaml


def _load_eval_file(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    raw = p.read_text(encoding="utf-8-sig")
    if p.suffix.lower() in {".yaml", ".yml"}:
        return yaml.safe_load(raw)
    return json.loads(raw)


def _matches_target(chunk: dict[str, Any], target: dict[str, Any]) -> bool:
    if chunk.get("document_id") != target.get("document_id"):
        return False
    target_heading = (target.get("heading_path") or "").strip()
    if target_heading:
        chunk_heading = (chunk.get("heading_path") or "").strip()
        if not chunk_heading.lower().startswith(target_heading.lower()):
            return False
    target_chunk_id = (target.get("chunk_id") or "").strip()
    if target_chunk_id and chunk.get("chunk_id") != target_chunk_id:
        return False
    must_contain = target.get("must_contain") or []
    if must_contain:
        text_lower = (chunk.get("retrieved_text") or "").lower()
        if not all(token.lower() in text_lower for token in must_contain):
            return False
    return True


def _dcg(grades: list[int], k: int) -> float:
    score = 0.0
    for idx, grade in enumerate(grades[:k], start=1):
        if grade > 0:
            score += (float(2 ** grade - 1)) / math.log2(idx + 1)
    return score


def evaluate_rag_dataset(
    rag_service,
    application_context,
    dataset_path: str | Path,
    collection: str | None = None,
) -> dict[str, Any]:
    payload = _load_eval_file(dataset_path)
    default_top_k = int(payload.get("default_top_k", 5))
    cases = payload.get("test_cases") or []
    if not cases:
        raise ValueError(f"No test_cases found in evaluation dataset: {dataset_path}")

    case_reports: list[dict[str, Any]] = []
    by_agent: dict[str, list[dict[str, float]]] = {}

    for case in cases:
        test_id = case["test_id"]
        agent_id = case["agent_id"]
        query = case["query"]
        top_k = int(case.get("top_k", default_top_k))
        targets = case.get("expected_targets") or []
        relevant_targets = [t for t in targets if int(t.get("grade", 1)) > 0]
        if not relevant_targets:
            raise ValueError(f"Test case {test_id} must define at least one expected_target with grade > 0")

        retrieved = rag_service.retrieve(
            application_context=application_context,
            agent_id=agent_id,
            query=query,
            top_k=top_k,
            collection=collection,
        )

        # Match each retrieved chunk to the highest-graded matching target
        rank_grades: list[int] = []
        rank_binary_hits: list[int] = []
        matched_target_indices: set[int] = set()
        first_relevant_rank: int | None = None

        for rank_idx, chunk in enumerate(retrieved[:top_k], start=1):
            best_grade = 0
            best_t_idx: int | None = None
            for t_idx, target in enumerate(targets):
                if _matches_target(chunk, target):
                    g = int(target.get("grade", 1))
                    if g > best_grade:
                        best_grade = g
                        best_t_idx = t_idx
            if best_t_idx is not None and best_grade > 0:
                rank_binary_hits.append(1)
                if first_relevant_rank is None:
                    first_relevant_rank = rank_idx
                # Only award graded DCG gain once per unique ground-truth target to prevent duplicate-chunk inflation
                if best_t_idx not in matched_target_indices:
                    rank_grades.append(best_grade)
                    matched_target_indices.add(best_t_idx)
                else:
                    rank_grades.append(0)
            else:
                rank_binary_hits.append(0)
                rank_grades.append(0)

        rr = (1.0 / first_relevant_rank) if first_relevant_rank is not None else 0.0
        precision_at_k = sum(rank_binary_hits) / float(top_k)
        recall_at_k = len(matched_target_indices) / float(len(relevant_targets))

        ideal_grades = sorted([int(t.get("grade", 1)) for t in relevant_targets], reverse=True)
        actual_dcg = _dcg(rank_grades, top_k)
        ideal_dcg = _dcg(ideal_grades, top_k)
        ndcg_at_k = (actual_dcg / ideal_dcg) if ideal_dcg > 0 else 0.0

        priority_hits = sum(1 for item in retrieved[:top_k] if item.get("policy_priority"))
        priority_rate = (priority_hits / float(len(retrieved[:top_k]))) if retrieved else 0.0

        metrics = {
            "mrr": round(rr, 4),
            "ndcg_at_k": round(ndcg_at_k, 4),
            "recall_at_k": round(recall_at_k, 4),
            "precision_at_k": round(precision_at_k, 4),
            "policy_priority_rate": round(priority_rate, 4),
        }
        by_agent.setdefault(agent_id, []).append(metrics)

        case_reports.append(
            {
                "test_id": test_id,
                "agent_id": agent_id,
                "top_k": top_k,
                "query": query,
                **metrics,
                "retrieved_chunks": [
                    {
                        "chunk_id": item["chunk_id"],
                        "document_id": item["document_id"],
                        "heading_path": item["heading_path"],
                        "distance": round(item["distance"], 4),
                        "policy_priority": item["policy_priority"],
                    }
                    for item in retrieved[:top_k]
                ],
            }
        )

    def _avg(items: list[dict[str, float]], key: str) -> float:
        return round(sum(x[key] for x in items) / float(len(items)), 4) if items else 0.0

    all_metrics = [c for group in by_agent.values() for c in group]
    agent_summary = {
        agent: {
            "cases": len(items),
            "MRR": _avg(items, "mrr"),
            "nDCG@K": _avg(items, "ndcg_at_k"),
            "Recall@K": _avg(items, "recall_at_k"),
            "Precision@K": _avg(items, "precision_at_k"),
            "PolicyPriorityRate@K": _avg(items, "policy_priority_rate"),
        }
        for agent, items in sorted(by_agent.items())
    }

    return {
        "application_id": application_context.application_id,
        "rag_scope_id": application_context.rag_scope_id,
        "total_cases": len(case_reports),
        "overall_metrics": {
            "MRR": _avg(all_metrics, "mrr"),
            "nDCG@K": _avg(all_metrics, "ndcg_at_k"),
            "Recall@K": _avg(all_metrics, "recall_at_k"),
            "Precision@K": _avg(all_metrics, "precision_at_k"),
            "PolicyPriorityRate@K": _avg(all_metrics, "policy_priority_rate"),
        },
        "by_agent": agent_summary,
        "cases": case_reports,
    }

```

---

### 13. Create `api.py` (FastAPI Production Endpoints for Flush, Replace, Hot-Reload & Eval)

Create `api.py` so your orchestration service or admin tooling can trigger surgical document flushes, version replacements, and policy matrix hot-reloads via HTTP without restarting the worker:

```python
"""FastAPI router exposing production RAG retrieval, surgical policy replacement, hot-reload, and evaluation.

Mount this router inside your orchestration or admin FastAPI application:
    runtime = ApplicationRAGRuntime("applications/digital_withdrawal")
    app.include_router(create_rag_router(runtime))
"""
from __future__ import annotations

import os
from fastapi import FastAPI

import csv
from pathlib import Path
import yaml

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .validation import digest
from .eval import evaluate_rag_dataset
from .ingestion import flush_documents, replace_document
from .runtime import ApplicationRAGRuntime
from .ingestion import flush_documents, ingest, replace_document


class RetrieveRequest(BaseModel):
    """Payload for agent-scoped semantic/hybrid evidence retrieval."""
    agent_id: str = Field(..., description="Consumer SDLC agent ID (e.g., SDLC-01 .. SDLC-05)")
    query: str = Field(..., description="Natural language or technical search query")
    top_k: int = Field(default=5, ge=1, le=50, description="Maximum number of evidence chunks to return")


class FlushDocumentsRequest(BaseModel):
    """Payload to surgically delete one or more expired/retired document IDs from Chroma partitions."""
    old_document_ids: list[str] = Field(..., min_length=1, description="List of expired document_ids to evict")


class ReplaceDocumentsRequest(BaseModel):
    """Payload to atomically evict expired document IDs and ingest replacement document IDs."""
    old_document_ids: list[str] = Field(..., min_length=1, description="Expired document_ids to flush (e.g. POL-AUTH-V1)")
    new_document_ids: list[str] = Field(..., min_length=1, description="New document_ids in manifest to ingest (e.g. POL-AUTH-V2)")


class EvalRequest(BaseModel):
    """Payload to run the RAG evaluation benchmark suite via API."""
    dataset_path: str = Field(default="eval_dataset.json", description="Path to evaluation dataset JSON/YAML")

class IngestPackRequest(BaseModel):
    """Payload to trigger full or incremental pack ingestion via API."""
    rebuild: bool = Field(default=False, description="If True, wipes existing scope collections before ingesting")
    confirm_collection: str | None = Field(
        default=None,
        description="Must match the base collection name when rebuild=True",
    )


class OnboardDocumentRequest(BaseModel):
    """Payload to upload a new/updated Markdown document, register it in the manifest, and ingest it."""
    document_id: str = Field(..., description="Unique document ID, e.g. DW-KB-013 or DW-KB-007-V2")
    title: str = Field(..., description="Human-readable document title")
    relative_path: str = Field(
        ...,
        description="Curated relative path starting with docs/ or knowledge/ and ending in .md (e.g. knowledge/DW-KB-013.md)",
    )
    markdown_content: str = Field(..., min_length=1, description="Full Markdown body of the document")
    knowledge_category: str = Field(..., description="Category used for HNSW partitioning, e.g. security, architecture")
    module_id: str | None = Field(default=None, description="Optional logical module key; defaults to knowledge_category")
    version: str = Field(default="1.0", description="Document version tag embedded into chunk_id")
    consumer_agents: list[str] = Field(..., min_length=1, description="Allowed agents, e.g. ['SDLC-01', 'SDLC-04']")
    priority_for_agents: list[str] = Field(
        default_factory=list,
        description="Agents in agent_retrieval_matrix.csv that should treat this document as a priority source",
    )
    canonicality: str = Field(
        default="curated",
        description="Must be one of: canonical_curated, curated, supporting_curated",
    )
    source_paths: list[str] = Field(default_factory=lambda: ["api_upload"], description="Original provenance paths")
    sensitivity: str = Field(default="synthetic_or_masked")
    synthetic_only: bool = Field(default=True)
    supersedes_document_ids: list[str] = Field(
        default_factory=list,
        description="Optional older document_ids (e.g. ['DW-KB-007']) to flush upon ingestion",
    )


def create_rag_router(runtime: ApplicationRAGRuntime) -> APIRouter:
    """Create a FastAPI APIRouter bound to a thread-safe `ApplicationRAGRuntime` instance."""
    router = APIRouter(prefix="/v1/rag", tags=["sel-sdlc-rag"])

    @router.post("/retrieve")
    def retrieve_endpoint(req: RetrieveRequest):
        """Retrieve policy-governed RAG evidence for a specific SDLC agent (auto-reloads if policy CSV changed)."""
        try:
            results = runtime.retrieve(agent_id=req.agent_id, query=req.query, top_k=req.top_k)
            return {"count": len(results), "evidence": results}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/documents/flush")
    def flush_documents_endpoint(req: FlushDocumentsRequest):
        """Surgically flush specific expired document_ids and hot-reload runtime policy state."""
        try:
            report = flush_documents(
                runtime.pack_path,
                runtime.profile_path,
                req.old_document_ids,
                store=runtime.rag_service.store,
            )
            reload_info = runtime.force_reload()
            return {**report, "runtime_reload": reload_info}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/documents/replace")
    def replace_documents_endpoint(req: ReplaceDocumentsRequest):
        """Surgically flush expired document_ids, ingest new versioned document_ids, and hot-reload runtime state."""
        try:
            report = replace_document(
                runtime.pack_path,
                runtime.profile_path,
                old_document_ids=req.old_document_ids,
                new_document_ids=req.new_document_ids,
                store=runtime.rag_service.store,
                embedder=runtime.rag_service.embedder,
            )
            reload_info = runtime.force_reload()
            return {**report, "runtime_reload": reload_info}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/runtime/reload")
    def reload_runtime_endpoint():
        """Force an immediate hot-reload of `agent_retrieval_matrix.csv` and `rag_ingestion_manifest.yaml`."""
        try:
            return runtime.force_reload()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/eval")
    def evaluate_endpoint(req: EvalRequest):
        """Execute the MRR, nDCG@K, Recall@K, and Precision@K evaluation loop and return the JSON report."""
        try:
            runtime.reload_if_changed()
            return evaluate_rag_dataset(
                runtime.rag_service,
                runtime.context,
                req.dataset_path,
                collection=runtime.context.collection_name,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/ingest")
    def ingest_pack_endpoint(req: IngestPackRequest):
        """Run incremental or full rebuild ingestion for all enabled documents in `rag_ingestion_manifest.yaml`."""
        try:
            stats = ingest(
                runtime.pack_path,
                runtime.profile_path,
                store=runtime.rag_service.store,
                embedder=runtime.rag_service.embedder,
                rebuild=req.rebuild,
                confirm_collection=req.confirm_collection,
            )
            reload_info = runtime.force_reload()
            return {**stats, "runtime_reload": reload_info}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/documents/onboard")
    def onboard_document_endpoint(req: OnboardDocumentRequest):
        """Write a Markdown document to the curated pack, register its SHA-256 in the manifest, and ingest it."""
        try:
            with runtime._lock:
                # 1. Validate curated path rules required by validation.py (must be inside docs/ or knowledge/ and .md)
                rel_path = Path(req.relative_path)
                if rel_path.is_absolute() or ".." in rel_path.parts or rel_path.suffix.lower() != ".md":
                    raise ValueError(f"Unapproved curated document path: {req.relative_path}")
                if rel_path.parts[0] not in {"docs", "knowledge"}:
                    raise ValueError("Document path must start with 'docs/' or 'knowledge/'")

                # 2. Write Markdown content to disk and compute exact SHA-256 hash
                target_file = runtime.pack_path / rel_path
                target_file.parent.mkdir(parents=True, exist_ok=True)
                raw_bytes = req.markdown_content.encode("utf-8")
                target_file.write_bytes(raw_bytes)
                content_hash = digest(raw_bytes)

                # 3. Update rag_ingestion_manifest.yaml with the new/updated document entry
                manifest_data = yaml.safe_load(runtime.manifest_path.read_text(encoding="utf-8-sig"))
                docs_list = manifest_data.get("documents") or []

                # Disable any superseded document IDs in the manifest so they aren't re-ingested later
                superseded_set = set(req.supersedes_document_ids)
                for existing_doc in docs_list:
                    if existing_doc.get("document_id") in superseded_set:
                        existing_doc["enabled"] = False

                new_entry = {
                    "ingestion_order": len(docs_list) + 1,
                    "enabled": True,
                    "file": str(rel_path).replace("\\", "/"),
                    "collection": manifest_data["collection"],
                    "document_id": req.document_id,
                    "title": req.title,
                    "knowledge_category": req.knowledge_category,
                    "module_id": req.module_id or req.knowledge_category,
                    "version": req.version,
                    "consumer_agents": req.consumer_agents,
                    "canonicality": req.canonicality,
                    "source_paths": req.source_paths,
                    "content_sha256": content_hash,
                    "sensitivity": req.sensitivity,
                    "synthetic_only": req.synthetic_only,
                }
                if req.supersedes_document_ids:
                    new_entry["supersedes_document_ids"] = req.supersedes_document_ids

                # Update in-place if document_id already exists, otherwise append
                updated_existing = False
                for idx, existing_doc in enumerate(docs_list):
                    if existing_doc.get("document_id") == req.document_id:
                        new_entry["ingestion_order"] = existing_doc.get("ingestion_order", idx + 1)
                        docs_list[idx] = new_entry
                        updated_existing = True
                        break
                if not updated_existing:
                    docs_list.append(new_entry)

                manifest_data["documents"] = docs_list
                runtime.manifest_path.write_text(
                    yaml.safe_dump(manifest_data, sort_keys=False, allow_unicode=True),
                    encoding="utf-8",
                )

                # 4. Update agent_retrieval_matrix.csv if priority_for_agents or superseded docs are specified
                if req.priority_for_agents or superseded_set:
                    with runtime.policy_path.open("r", encoding="utf-8-sig", newline="") as handle:
                        reader = csv.DictReader(handle)
                        fieldnames = reader.fieldnames or []
                        rows = list(reader)

                    for row in rows:
                        agent = (row.get("agent") or "").strip()
                        current_pri = [
                            x.strip()
                            for x in (row.get("priority_rag_documents") or "").split(";")
                            if x.strip() and x.strip() not in superseded_set
                        ]
                        if agent in req.priority_for_agents and req.document_id not in current_pri:
                            current_pri.append(req.document_id)
                        row["priority_rag_documents"] = "; ".join(current_pri)

                    with runtime.policy_path.open("w", encoding="utf-8-sig", newline="") as handle:
                        writer = csv.DictWriter(handle, fieldnames=fieldnames)
                        writer.writeheader()
                        writer.writerows(rows)

                # 5. Execute incremental ingestion (or surgical replacement) and hot-reload runtime
                if req.supersedes_document_ids:
                    ingest_report = replace_document(
                        runtime.pack_path,
                        runtime.profile_path,
                        old_document_ids=req.supersedes_document_ids,
                        new_document_ids=[req.document_id],
                        store=runtime.rag_service.store,
                        embedder=runtime.rag_service.embedder,
                    )
                else:
                    ingest_report = ingest(
                        runtime.pack_path,
                        runtime.profile_path,
                        store=runtime.rag_service.store,
                        embedder=runtime.rag_service.embedder,
                        rebuild=False,
                    )

                reload_info = runtime.force_reload()
                return {
                    "onboarded_document_id": req.document_id,
                    "content_sha256": content_hash,
                    "ingest_report": ingest_report,
                    "runtime_reload": reload_info,
                }
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    return router

def create_app() -> FastAPI:
    """ASGI application factory for standalone RAG server deployment."""
    app_name = os.environ.get("DEFAULT_APPLICATION", "digital_withdrawal")
    app_dir = os.path.join("applications", app_name)
    
    # Initialize the thread-safe runtime once at worker startup
    runtime = ApplicationRAGRuntime(app_dir)
    
    app = FastAPI(
        title="SEL SDLC RAG Service",
        version="1.0.0",
        description="Production application-scoped RAG retrieval, surgical flush, and evaluation API.",
    )
    app.include_router(create_rag_router(runtime))
    return app

app = create_app()

```

---

## Part 3: Instructions to Implement Your Evaluation Dataset (`eval_dataset.json`)

Create `applications/digital_withdrawal/rag_ingestion_pack/manifests/eval_dataset.json` (or anywhere on disk) using the following structure and rules:

### 1. Grading Scale Rules (0 to 3)

* **`grade: 3` (Primary Canonical Evidence):** The target `document_id` is listed in `priority_rag_documents` for that `agent_id` in `agent_retrieval_matrix.csv`, and the `heading_path` points to the exact section answering the question.
* **`grade: 2` (Secondary Priority / Architectural Context):** The target `document_id` is in `priority_rag_documents`, providing supporting context (e.g., `DW-SDD-001` overview section).
* **`grade: 1` (Permitted Non-Priority Evidence):** The `document_id` is permitted in `consumer_agents` inside `rag_ingestion_manifest.yaml`, but is *not* a priority document for that agent.

### 2. Template (`eval_dataset.json`)

```json
{
  "dataset_version": "1.0",
  "application_id": "DIGITAL_WITHDRAWAL",
  "rag_scope_id": "digital_withdrawal",
  "default_top_k": 5,
  "test_cases": [
    {
      "test_id": "EVAL-SDLC01-001",
      "agent_id": "SDLC-01",
      "query": "What is the current 16-agent business colony workflow and human approval gate for full withdrawal?",
      "top_k": 5,
      "expected_targets": [
        {
          "document_id": "DW-SDD-001",
          "heading_path": "",
          "grade": 3,
          "must_contain": ["AG-00", "approval"]
        },
        {
          "document_id": "DW-KB-002",
          "heading_path": "",
          "grade": 2
        }
      ]
    },
    {
      "test_id": "EVAL-SDLC04-001",
      "agent_id": "SDLC-04",
      "query": "How are SQLite WAL mode persistence and SHA-256 hash-chained audit events implemented in the backend?",
      "top_k": 5,
      "expected_targets": [
        {
          "document_id": "DW-KB-006",
          "heading_path": "",
          "grade": 3,
          "must_contain": ["SQLite"]
        },
        {
          "document_id": "DW-KB-007",
          "heading_path": "",
          "grade": 3,
          "must_contain": ["SHA-256"]
        },
        {
          "document_id": "DW-SDD-001",
          "heading_path": "",
          "grade": 2
        }
      ]
    }
  ]
}

```

*(Tip: Once you run `inspect` or `query` on your ingested markdown files, copy the exact `heading_path` strings—or their top-level prefix like `"1. Solution Architecture"`—into `"heading_path"` for strict section-level evaluation).*

### 3. How to Run the New Workflows via CLI (PowerShell)

1. **Rebuild with Partitioned Collections & Hierarchical Chunk IDs:**
```powershell
python -m your_package.cli rebuild --application digital_withdrawal --confirm-collection digital_withdrawal

```


2. **Replace an Expired Policy Document (`DW-KB-007` $\rightarrow$ `DW-KB-007-V2`) Without Flushing the Database:**
* Update `rag_ingestion_manifest.yaml` (remove or disable `DW-KB-007`, add `DW-KB-007-V2` with `"version": "2.0"` and `"module_id": "security"`) and update `agent_retrieval_matrix.csv`.
* Run:
```powershell
python -m your_package.cli replace-doc --application digital_withdrawal --old-docs DW-KB-007 --new-docs DW-KB-007-V2

```




3. **Run the Full RAG Evaluation Loop (MRR, nDCG@K, Recall@K, Precision@K):**
```powershell
python -m your_package.cli eval --application digital_withdrawal --eval-file applications/digital_withdrawal/rag_ingestion_pack/manifests/eval_dataset.json

```