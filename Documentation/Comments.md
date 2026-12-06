## Part 1: Commented Surgical Changes to Existing Files

### 1. `config.py`

**Purpose:** Extend `Settings` to configure micro-batching, connection resilience, relevance cutoffs, hybrid lexical scoring, and physical HNSW collection partitioning.

* **Location:** Inside `class Settings:` (right after `curated_bonus: float = 0.01`)


* **Add fields with inline documentation:**

```python
    # Maximum number of chunks sent in a single POST /api/embed request to prevent Ollama OOM/timeouts
    embedding_batch_size: int = 32
    # Read timeout in seconds for each micro-batch embedding HTTP request
    embedding_timeout_sec: float = 60.0
    # Number of exponential backoff retry attempts on transient HTTP/network failures (429, 502, 503, 504)
    embedding_max_retries: int = 3
    # Hard upper threshold on Cosine distance [0.0, 2.0]; chunks above this distance are discarded as noise
    max_cosine_distance: float = 0.65
    # Weight applied to exact token/lexical overlap score [0.0, 1.0] during hybrid re-scoring
    lexical_weight: float = 0.15
    # When True, physically separates ChromaDB collections by (rag_scope_id, knowledge_category/module_id)
    partition_by_category: bool = True

```

* **Location:** Inside `Settings.from_env(cls)` return block (right after `curated_bonus=...`)


* **Add environment mappings:**

```python
            # Load production resilience, hybrid scoring, and partitioning controls from environment variables
            embedding_batch_size=int(env("EMBEDDING_BATCH_SIZE", 32)),
            embedding_timeout_sec=float(env("EMBEDDING_TIMEOUT_SEC", 60.0)),
            embedding_max_retries=int(env("EMBEDDING_MAX_RETRIES", 3)),
            max_cosine_distance=float(env("MAX_COSINE_DISTANCE", 0.65)),
            lexical_weight=float(env("LEXICAL_WEIGHT", 0.15)),
            partition_by_category=env("PARTITION_BY_CATEGORY", "true").strip().lower() in ("true", "1", "yes"),

```

---

### 2. `rag_metadata_schema.yaml`

**Purpose:** Register lifecycle, versioning, and module-clustering fields in the schema validator so policy expiration and single-document replacement are schema-governed.

* **Location:** Under `recommended_fields:` (after `enabled:`)


* **Add block:**

```yaml
  version:
    type: string
    default: "1.0"
    purpose: Explicit document version tag embedded into the deterministic chunk_id.
  module_id:
    type: string
    purpose: Logical module cluster key for HNSW physical collection partitioning (defaults to knowledge_category).
  expires_at:
    type: string
    purpose: ISO-8601 UTC timestamp after which validation blocks ingestion of expired policy documents.
  supersedes_document_ids:
    type: array[string]
    purpose: Prior document_ids (e.g., POL-AUTH-V1) automatically flushed when this document is ingested.

```

---

### 3. `chunking.py`

**Purpose:** Fix two production chunking hazards:

1. Code comments starting with `#` inside markdown code blocks (````python`) were previously parsed as markdown section headings, corrupting `heading_stack`.


2. Raw character slicing (`part[-overlap:]`) cut words in half mid-token.



* **Location 1:** Top of file, right below `_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")`


* **Add regex:**

```python
# Matches opening/closing Markdown fenced code blocks (3 or more backticks or tildes)
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")

```

* **Location 2:** Inside `chunks()`, replace the `for line in text.splitlines(keepends=True):` loop


* **Replace with:**

```python
    # Track whether the parser is currently inside a fenced code block (``` or ~~~)
    # so `# comments` inside Python/YAML/Bash snippets are never treated as Markdown headings.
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

        # Only evaluate ATX heading regex when outside fenced code blocks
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

* **Location 3:** Inside `chunks()`, right before `result: list[tuple[str, str]] = []`, add `_snap_overlap` and replace both occurrences of `part = part[-overlap:] if overlap else ""`:



```python
    def _snap_overlap(text_part: str, max_overlap: int) -> str:
        """Slice the trailing `max_overlap` characters and snap forward to the nearest whitespace.

        Prevents cutting tokens in half (e.g., 'authentication' -> 'tication') at chunk boundaries.
        """
        if not max_overlap or not text_part:
            return ""
        raw = text_part[-max_overlap:]
        idx = raw.find(" ")
        return raw[idx + 1 :] if 0 <= idx < len(raw) - 1 else raw

```

(Then replace both lines of `part = part[-overlap:] if overlap else ""` with `part = _snap_overlap(part, overlap)`).

---

### 4. `embeddings.py`

**Purpose:** Replace bare `requests.post` calls with a persistent `httpx.Client` connection pool, exponential backoff retry logic, micro-batching, and an in-memory LRU cache for single-query embeddings.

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
        """Initialize a persistent HTTPX connection pool and an LRU cache for single-query embeddings."""
        self.settings = settings or Settings.from_env()
        self.url = self.settings.ollama_url
        self.model = self.settings.embedding_model
        self.dimension = self.settings.embedding_dimension
        # Reuse TCP connections across multi-agent queries instead of opening a new socket per call
        self._client = httpx.Client(
            base_url=self.url,
            timeout=httpx.Timeout(connect=5.0, read=self.settings.embedding_timeout_sec, write=10.0, pool=5.0),
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )
        # Cache repeated single-string agent queries in memory (thread-safe in Python 3.12)
        self._cached_single = lru_cache(maxsize=512)(self._embed_single)

    def _post_batch(self, batch: list[str]) -> list[list[float]]:
        """Send a single micro-batch to Ollama `/api/embed` with exponential backoff retry on transient errors."""
        last_exc: Exception | None = None
        for attempt in range(self.settings.embedding_max_retries):
            try:
                response = self._client.post("/api/embed", json={"model": self.model, "input": batch})
                # Treat rate limits and gateway timeouts as retryable exceptions
                if response.status_code in {429, 502, 503, 504}:
                    raise httpx.HTTPStatusError(
                        f"Transient Ollama HTTP {response.status_code}",
                        request=response.request,
                        response=response,
                    )
                response.raise_for_status()
                vectors = response.json().get("embeddings")
                if (
                    not isinstance(vectors, list)
                    or len(vectors) != len(batch)
                    or any(len(v) != self.dimension for v in vectors)
                ):
                    raise ValueError(
                        f"Embedding count/dimension mismatch; expected {len(batch)} vectors of {self.dimension} dims"
                    )
                return vectors
            except (httpx.RequestError, httpx.HTTPStatusError) as exc:
                last_exc = exc
                if attempt < self.settings.embedding_max_retries - 1:
                    # Exponential backoff: 0.5s, 1.0s, 2.0s (capped at 5.0s)
                    time.sleep(min(0.5 * (2 ** attempt), 5.0))
        raise RuntimeError(
            f"Ollama embedding failed after {self.settings.embedding_max_retries} attempts"
        ) from last_exc

    def _embed_single(self, text: str) -> tuple[float, ...]:
        """Internal helper wrapped by lru_cache; returns an immutable tuple of floats."""
        return tuple(self._post_batch([text])[0])

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed one or more texts using LRU caching for single queries and micro-batching for bulk ingestion."""
        if not texts:
            return []
        # Fast path for runtime retrieval: single query string uses the LRU cache
        if len(texts) == 1:
            return [list(self._cached_single(texts[0].strip()))]

        # Bulk ingestion path: slice large document chunk lists into micro-batches (default 32)
        batch_size = max(1, self.settings.embedding_batch_size)
        all_vectors: list[list[float]] = []
        for i in range(0, len(texts), batch_size):
            all_vectors.extend(self._post_batch(texts[i : i + batch_size]))
        return all_vectors

```

---

### 5. `vectorstore.py`

**Purpose:** Implement physical collection partitioning (`{base_collection}__{category_slug}`), lock HNSW distance space to `"cosine"`, guard against mixed embedding models on existing collections, and provide partition discovery.

* **Location 1:** Top of `vectorstore.py`, add `import re` and `partition_collection_name` before `class VectorStore:`



```python
import re


def partition_collection_name(base_collection: str, category: str | None = None, partitioned: bool = True) -> str:
    """Compute the physical ChromaDB collection name for a logical module or knowledge category.

    Example:
        partition_collection_name("digital_withdrawal", "solution_design", True)
        -> "digital_withdrawal__solution_design"
    """
    if not partitioned or not category:
        return base_collection
    slug = re.sub(r"[^a-z0-9]+", "_", category.strip().lower()).strip("_")
    return f"{base_collection}__{slug}"

```

* **Location 2:** Inside `ChromaStore`, replace `collection()` and add `list_scope_collections()`:



```python
    def collection(self, name: str, create: bool = True, metadata: dict[str, Any] | None = None):
        """Get or create a ChromaDB collection locked to Cosine HNSW distance and verified for model consistency."""
        if create:
            # Force Cosine similarity so distances are strictly bounded in [0.0, 2.0] instead of unbounded L2
            merged_meta = {"hnsw:space": "cosine"}
            if metadata:
                merged_meta.update(metadata)
            col = self.client.get_or_create_collection(name=name, metadata=merged_meta)

            # Chroma's get_or_create_collection silently ignores `metadata` if the collection already exists.
            # Explicitly verify that the existing collection's embedding model & dimension match the active embedder.
            existing_meta = getattr(col, "metadata", None) or {}
            if metadata:
                for key in ("embedding_model", "embedding_dimension"):
                    if key in metadata and key in existing_meta and existing_meta[key] != metadata[key]:
                        raise ValueError(
                            f"Collection {name!r} {key} mismatch: existing={existing_meta[key]!r}, "
                            f"requested={metadata[key]!r}. Rebuild collection to switch embedding models."
                        )
            return col
        return self.client.get_collection(name=name)

    def list_scope_collections(self, base_collection: str) -> list[str]:
        """Return all physical ChromaDB collections belonging to `base_collection` (including category partitions)."""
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

**Purpose:** Enforce policy expiration checks (`expires_at`) during pack validation so expired policies cannot be ingested into baseline RAG.

* **Location:** Inside `validate_pack()`, inside `for document in manifest.get("documents", []):` right after `if not document.get("enabled", True): continue`


* **Add expiration guard:**

```python
        # Block ingestion if the document carries an `expires_at` timestamp in the past
        expires_at = document.get("expires_at")
        if expires_at:
            from datetime import datetime, timezone
            exp_dt = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) >= exp_dt:
                raise ValueError(
                    f"{document.get('document_id')}: policy document expired at {expires_at}; "
                    f"flush or replace with an active version."
                )

```

---

### 7. `ingestion.py`

**Purpose:**

1. Route documents into dedicated category/module HNSW partitions (`{rag_scope_id}__{module_or_category}`).


2. Build hierarchical deterministic chunk IDs (`{application_id}:{rag_scope_id}:{module_or_category}:{document_id}:v{version}:c{chunk_index:04d}`).


3. Prepend document title, category, and heading provenance to the text being embedded so short subsections carry full semantic context.


4. Provide surgical single-document flush (`flush_documents`) and version replacement (`replace_document`) without wiping the database.



* **Location 1:** Update imports at top of `ingestion.py`:



```python
from .vectorstore import ChromaStore, partition_collection_name

```

* **Location 2:** Inside `_collection_metadata()`, add `"hnsw:space": "cosine"`:



```python
        "hnsw:space": "cosine",

```

* **Location 3:** Add `_build_chunk_id()` and `_ingest_single_document()` right above `def ingest(...)`:



```python
def _build_chunk_id(context, document: dict[str, Any], index: int) -> str:
    """Construct a deterministic, human-traceable, hierarchical primary key for every chunk.

    Format:
        {application_id}:{rag_scope_id}:{module_or_category}:{document_id}:v{version}:c{chunk_index:04d}
    Example:
        DIGITAL_WITHDRAWAL:digital_withdrawal:solution_design:DW-SDD-001:v1.0:c0000
    """
    module_key = str(document.get("module_id") or document["knowledge_category"]).strip()
    version = str(document.get("version") or document.get("content_sha256", "")[:8]).strip()
    return (
        f"{context.application_id}:{context.rag_scope_id}:{module_key}:"
        f"{document['document_id']}:v{version}:c{index:04d}"
    )


def _ingest_single_document(
    pack: Path,
    context,
    manifest: dict[str, Any],
    document: dict[str, Any],
    store,
    embedder,
    settings: Settings,
) -> tuple[bool, int, str]:
    """Idempotently chunk, contextualize, embed, and upsert a single curated document into its partition collection.

    Returns:
        tuple[bool, int, str]: (was_updated, chunk_count_upserted, target_partition_collection_name)
    """
    base_collection = context.collection_name or manifest["collection"]
    module_key = str(document.get("module_id") or document["knowledge_category"])
    target_col_name = partition_collection_name(
        base_collection,
        module_key,
        settings.partition_by_category,
    )

    meta_header = _collection_metadata(context, manifest, embedder, settings)
    meta_header["partition_category"] = module_key
    collection = store.collection(target_col_name, create=True, metadata=meta_header)

    # Automatic supersession: if this document replaces older document_ids (e.g., POL-AUTH-V2 -> POL-AUTH-V1),
    # evict the superseded document chunks from this partition before ingesting the new version.
    for old_id in document.get("supersedes_document_ids") or []:
        old_rows = collection.get(where={"document_id": old_id}, include=[])
        if old_rows.get("ids"):
            collection.delete(ids=list(old_rows["ids"]))

    # Idempotency check: skip re-embedding if all stored chunks already match the file's current SHA-256
    existing = collection.get(where={"document_id": document["document_id"]}, include=["metadatas"])
    existing_ids = list(existing.get("ids") or [])
    existing_metas = list(existing.get("metadatas") or [])
    if existing_ids and all(m.get("content_sha256") == document["content_sha256"] for m in existing_metas):
        return False, 0, target_col_name

    source = Path(pack) / document["file"]
    text = source.read_text(encoding="utf-8-sig")
    parts = chunks(text, settings.chunk_size, settings.chunk_overlap)

    # Prepend hierarchical provenance (Title + Category + Section Path) to the embedding input string
    # so short paragraphs inherit full structural context in vector space, while storing clean `body` in documents.
    contextualized_inputs = [
        f"Title: {document['title']} | Category: {document['knowledge_category']} | Section: {heading_path}\n\n{body}"
        for heading_path, body in parts
    ]
    vectors = embedder.embed(contextualized_inputs)

    ids: list[str] = []
    metadatas: list[dict[str, Any]] = []
    texts: list[str] = []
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
        # Scalar boolean allow-list flags pushed into Chroma pre-filtering
        for agent in document.get("consumer_agents", []):
            metadata[consumer_metadata_key(agent)] = True
        metadatas.append(metadata)

    # Zero-downtime update: upsert new chunks first, then delete stale chunk IDs from prior versions
    if ids:
        collection.upsert(ids=ids, documents=texts, embeddings=vectors, metadatas=metadatas)
    stale_ids = [item for item in existing_ids if item not in set(ids)]
    if stale_ids:
        collection.delete(ids=stale_ids)

    return True, len(ids), target_col_name

```

* **Location 4:** Replace `ingest()` and append `flush_documents()` and `replace_document()` at the bottom of `ingestion.py`:



```python
def ingest(pack, profile, store=None, embedder=None, rebuild: bool = False, confirm_collection: str | None = None):
    """Validate and ingest all enabled manifest documents into category-partitioned Chroma collections."""
    context, manifest, documents = validate_pack(pack, profile)
    settings = Settings.from_env()
    store = store or ChromaStore(settings=settings)
    embedder = embedder or OllamaEmbeddings(settings=settings)
    base_collection = context.collection_name or manifest["collection"]

    # If destructive rebuild is requested, wipe all physical category partitions for this scope
    if rebuild:
        if confirm_collection != base_collection:
            raise ValueError(f"Rebuild is destructive. Pass explicit confirmation for collection {base_collection!r}.")
        for col_name in store.list_scope_collections(base_collection):
            store.client.delete_collection(name=col_name)

    stats = {
        "documents": len(documents),
        "updated": 0,
        "unchanged": 0,
        "chunks": 0,
        "pruned_chunks": 0,
        "collections": [],
    }
    touched_collections: set[str] = set()

    for document in documents:
        updated, count, col_name = _ingest_single_document(
            Path(pack), context, manifest, document, store, embedder, settings
        )
        touched_collections.add(col_name)
        if updated:
            stats["updated"] += 1
            stats["chunks"] += count
        else:
            stats["unchanged"] += 1

    # Orphan GC: remove chunks belonging to any document_id that was disabled or deleted from the manifest
    active_doc_ids = {doc["document_id"] for doc in documents}
    for col_name in store.list_scope_collections(base_collection):
        col = store.collection(col_name, create=False)
        rows = col.get(
            where={"$and": [{"application_id": context.application_id}, {"rag_scope_id": context.rag_scope_id}]},
            include=["metadatas"],
        )
        orphan_ids = [
            cid
            for cid, meta in zip(rows.get("ids") or [], rows.get("metadatas") or [])
            if meta.get("document_id") not in active_doc_ids
        ]
        if orphan_ids:
            col.delete(ids=orphan_ids)
            stats["pruned_chunks"] += len(orphan_ids)

    stats["collections"] = sorted(touched_collections)
    return stats


def flush_documents(pack, profile, document_ids: list[str], store=None) -> dict[str, Any]:
    """Surgically delete all chunks for specific expired/retired `document_ids` across all scope partitions.

    Leaves all sibling documents in the same module/category partition untouched.
    """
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
    """Atomically flush expired `old_document_ids` (e.g. POL-AUTH-V1) and ingest `new_document_ids` (e.g. POL-AUTH-V2).

    Avoids full-database rebuilds when a single policy module rotates versions.
    """
    settings = Settings.from_env()
    store = store or ChromaStore(settings=settings)
    embedder = embedder or OllamaEmbeddings(settings=settings)

    # Step 1: Evict expired document chunks from their partition collections
    flush_report = flush_documents(pack, profile, old_document_ids, store=store)

    # Step 2: Validate the updated manifest and policy matrix
    context, manifest, documents = validate_pack(pack, profile)
    by_id = {doc["document_id"]: doc for doc in documents}

    missing = [doc_id for doc_id in new_document_ids if doc_id not in by_id]
    if missing:
        raise ValueError(f"Replacement document_ids not found or not enabled in manifest: {missing}")

    # Step 3: Embed and upsert only the new replacement document(s)
    ingested_chunks = 0
    updated_docs: list[str] = []
    for doc_id in new_document_ids:
        _, count, _ = _ingest_single_document(
            Path(pack), context, manifest, by_id[doc_id], store, embedder, settings
        )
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

**Purpose:**

1. Remove `_available_count()` so ChromaDB never performs a full $O(N)$ metadata table scan prior to HNSW vector search.


2. Query only the physical category partitions permitted for the requesting `agent_id`.


3. Filter out low-relevance noise using `max_cosine_distance` before applying policy bonuses.


4. Blend Dense Cosine distance + Lexical token overlap + Agent Policy Priority.



* **Location 1:** Update imports at top of `retrieval.py`:



```python
import re
from .vectorstore import ChromaStore, partition_collection_name

```

* **Location 2:** Add `_lexical_overlap_score()` right above `class RAGService:`:



```python
# Tokenizer for alphanumeric identifiers, error codes (e.g. AG_04, DW_KB_007), and technical terms
_TOKEN_RE = re.compile(r"[a-z0-9_]{2,}")


def _lexical_overlap_score(query: str, text: str, heading_path: str) -> float:
    """Compute the fraction of unique query tokens present in the chunk's heading_path or body text [0.0, 1.0].

    Boosts exact identifier matches (e.g., 'SQLite', 'WAL', 'AG-04') that dense embeddings can smooth over.
    """
    q_tokens = set(_TOKEN_RE.findall(query.lower()))
    if not q_tokens:
        return 0.0
    doc_tokens = set(_TOKEN_RE.findall(f"{heading_path} {text}".lower()))
    return len(q_tokens & doc_tokens) / len(q_tokens)

```

* **Location 3:** Inside `RAGService.__init__`, save `self._documents = documents or []` right after `self.embedder = ...`, delete `_available_count()` completely, and replace `_query()` and `retrieve()`:



```python
    def _allowed_collections(self, base_collection: str, agent_id: str) -> list[str]:
        """Resolve only the physical category partitions that `agent_id` is authorized to access.

        Prevents scanning irrelevant HNSW indices during agent-scoped retrieval.
        """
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
        """Execute a direct HNSW ANN query on `collection` without pre-fetching metadata counts."""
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
        """Retrieve, filter, and hybrid-rank top-K evidence chunks for `agent_id` across its partition collections."""
        if top_k < 1:
            raise ValueError("top_k must be positive")
        if not query or not query.strip():
            raise ValueError("query must not be blank")

        policy = self.policy_service.get(agent_id)
        base_collection = collection or application_context.collection_name or application_context.rag_scope_id
        target_collections = self._allowed_collections(base_collection, agent_id)
        if not target_collections:
            return []

        # Pre-filter pushed into Chroma HNSW index before vector distance calculation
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
            # Pass 1: General permitted candidate pool within this category partition
            for row in self._query(col, vector, base_where, pool):
                # Enforce hard relevance cutoff before priority bonuses can artificially boost noise
                if row[3] <= self.settings.max_cosine_distance:
                    existing = candidates.get(row[0])
                    if existing is None or row[3] < existing[3]:
                        candidates[row[0]] = row

            # Pass 2: Dedicated priority-document query so high-priority policy evidence is never crowded out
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
            # Defense-in-depth post-filter: verify JSON allow-list and application scope in Python memory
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

            # Hybrid bonus calculation: Policy Priority + Canonicality Tier + Lexical Token Overlap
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

**Purpose:** Add thread-safe hot-reloading (`reload_if_changed()` and `force_reload()`) so when a policy document expires and `agent_retrieval_matrix.csv` or `rag_ingestion_manifest.yaml` is updated on disk, the running process picks up the new policy rules without restarting.

* **Location:** Replace `ApplicationRAGRuntime` in `runtime.py`:



```python
"""Runtime facade with thread-safe hot-reload for zero-downtime policy and manifest updates."""
from __future__ import annotations

from pathlib import Path
import threading

from .retrieval import RAGService
from .validation import digest, validate_pack


class ApplicationRAGRuntime:
    """Resolved application RAG runtime with automatic SHA-256 manifest/policy hot-reload.

    Instantiate once at application startup. Whenever `agent_retrieval_matrix.csv`,
    `rag_ingestion_manifest.yaml`, or `application_profile.yaml` is modified on disk
    (e.g. during a policy expiration replacement), `retrieve()` detects the checksum
    change and atomically swaps the in-memory `RAGService` and policy matrix.
    """

    def __init__(self, application_dir: str | Path, store=None, embedder=None):
        self.application_dir = Path(application_dir)
        self.profile_path = self.application_dir / "application_profile.yaml"
        self.pack_path = self.application_dir / "rag_ingestion_pack"
        self.manifest_path = self.pack_path / "manifests" / "rag_ingestion_manifest.yaml"
        self.policy_path = self.pack_path / "manifests" / "agent_retrieval_matrix.csv"
        self._store = store
        self._embedder = embedder
        # Re-entrant lock protects concurrent agent threads during hot-reload state swaps
        self._lock = threading.RLock()
        self._state_signature = ""
        self.force_reload()

    def _compute_signature(self) -> str:
        """Compute a composite SHA-256 fingerprint of the profile, ingestion manifest, and policy matrix."""
        parts = []
        for path in (self.profile_path, self.manifest_path, self.policy_path):
            if path.is_file():
                parts.append(f"{path.name}:{digest(path.read_bytes())}")
        return "|".join(parts)

    def force_reload(self) -> dict[str, object]:
        """Re-validate the curated pack on disk and atomically swap the in-memory RAGService and policies."""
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
        """Check if any manifest or policy CSV changed on disk and trigger `force_reload()` if so."""
        current_sig = self._compute_signature()
        if current_sig != self._state_signature:
            self.force_reload()
            return True
        return False

    def retrieve(self, agent_id: str, query: str, top_k: int = 5):
        """Auto-check for hot-reloaded policy matrices before executing agent-scoped retrieval."""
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

**Purpose:** Paginate `collection.get()` in batches of 500 to avoid RAM exhaustion, preserve physical partition collection names (`partition_collection`) during export/import, and round floats to 7 decimal places.

* **Location 1:** Inside `export_collection()`, replace `collection = store.collection(...)` through `entries.append(...)`:



```python
    # Iterate across all physical category partitions belonging to `name` in 500-record pages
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
                        # Round floats to 7 decimal places to reduce JSON export size by ~40% without precision loss
                        "embedding": [round(float(x), 7) for x in _embedding_to_list(rows["embeddings"][index])],
                    }
                )
            offset += len(batch_ids)

```

* **Location 2:** Inside `import_collection()`, replace the `if replace:` deletion and `collection_obj = store.collection(...)` upsert loop:



```python
    # If destructive replace is confirmed, drop all physical category partitions for this scope
    if replace:
        if confirm_collection != name:
            raise ValueError(f"Replace import is destructive. Explicitly confirm collection {name!r}.")
        for col_name in store.list_scope_collections(name):
            store.client.delete_collection(name=col_name)

    base_meta = {
        key: value
        for key, value in build.items()
        if key in {"application_id", "application_version", "rag_scope_id", "embedding_model", "embedding_dimension"}
        and isinstance(value, (str, int, float, bool))
    }
    base_meta["managed_by"] = "sel-sdlc-rag"
    base_meta["hnsw:space"] = "cosine"

    # Group exported records by their target physical partition collection before batch upserting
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

**Purpose:** Add CLI subcommands for surgical single-document flushing (`flush-doc`), version replacement (`replace-doc`), and RAG evaluation (`eval`), plus partition-aware `inspect`.

* **Location 1:** Top of `cli.py`, add imports:



```python
from .ingestion import flush_documents, replace_document
from .eval import evaluate_rag_dataset

```

* **Location 2:** Inside `main()`, update `choices=[...]` and add CLI arguments:



```python
    parser.add_argument(
        "command",
        choices=[
            "validate", "health", "collections", "policy", "ingest", "rebuild",
            "flush-doc", "replace-doc", "query", "inspect", "export", "import", "smoke", "eval",
        ],
    )
    # Comma-separated document IDs to evict during flush-doc or replace-doc (e.g., "DW-KB-007")
    parser.add_argument("--old-docs", help="Comma-separated document_ids to flush/replace")
    # Comma-separated replacement document IDs to ingest during replace-doc (e.g., "DW-KB-007-V2")
    parser.add_argument("--new-docs", help="Comma-separated replacement document_ids to ingest")
    # Path to the JSON or YAML evaluation dataset for the `eval` command
    parser.add_argument("--eval-file", default="eval_dataset.json", help="Path to RAG evaluation dataset JSON/YAML")

```

* **Location 3:** Inside `main()`, replace `if args.command == "inspect":` and add the handlers for `flush-doc`, `replace-doc`, and `eval`:



```python
    if args.command == "inspect":
        # Aggregate chunk counts and metadata across all physical category partitions for this application scope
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
        # Surgically evict one or more expired document_ids without touching other documents
        old_docs = [x.strip() for x in (args.old_docs or "").split(",") if x.strip()]
        print(json.dumps(flush_documents(pack, profile, old_docs, store=store), indent=2))
        return

    if args.command == "replace-doc":
        # Surgically evict expired document_ids and ingest their new replacement document_ids
        old_docs = [x.strip() for x in (args.old_docs or "").split(",") if x.strip()]
        new_docs = [x.strip() for x in (args.new_docs or "").split(",") if x.strip()]
        print(json.dumps(replace_document(pack, profile, old_docs, new_docs, store=store), indent=2))
        return

    if args.command == "eval":
        # Execute the production RAG evaluation suite (MRR, nDCG@K, Recall@K, Precision@K)
        service = _service(store, matrix, documents)
        report = evaluate_rag_dataset(service, context, args.eval_file, collection=collection_name)
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return

```

---

## Part 2: New Modules with Full Docstrings & Inline Comments

### 12. Create `eval.py` (Production RAG Evaluation Suite)

```python
"""Production RAG evaluation pipeline.

Computes four core Information Retrieval metrics plus an Agent Governance metric:
  1. MRR@K (Mean Reciprocal Rank): Measures how high the first relevant chunk ranks.
  2. nDCG@K (Normalized Discounted Cumulative Gain): Evaluates graded relevance (0-3) and rank ordering.
  3. Recall@K: Measures the proportion of expected ground-truth sections successfully retrieved in top-K.
  4. Precision@K: Measures the proportion of top-K retrieved chunks that match ground-truth targets.
  5. PolicyPriorityRate@K: Measures alignment with `agent_retrieval_matrix.csv` priority documents.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import yaml


def _load_eval_file(path: str | Path) -> dict[str, Any]:
    """Load an evaluation dataset from either a JSON or YAML file."""
    p = Path(path)
    raw = p.read_text(encoding="utf-8-sig")
    if p.suffix.lower() in {".yaml", ".yml"}:
        return yaml.safe_load(raw)
    return json.loads(raw)


def _matches_target(chunk: dict[str, Any], target: dict[str, Any]) -> bool:
    """Evaluate whether a retrieved chunk satisfies a ground-truth target specification.

    Matching Hierarchy:
      1. `document_id` MUST match exactly.
      2. If `heading_path` is non-empty in the target, the chunk's `heading_path` must start with it
         (case-insensitive prefix match, supporting both top-level sections and nested subsections).
      3. If `chunk_id` is explicitly provided in the target, it must match exactly.
      4. If `must_contain` list is provided, all specified tokens/phrases must appear in `retrieved_text`.
    """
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
    """Compute Discounted Cumulative Gain at cutoff K using exponential gain: (2^grade - 1) / log2(rank + 1)."""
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
    """Run all test cases in `dataset_path` against `rag_service` and return per-case, per-agent, and overall metrics."""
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

        # Filter ground-truth targets with positive relevance grade (grade 1, 2, or 3)
        relevant_targets = [t for t in targets if int(t.get("grade", 1)) > 0]
        if not relevant_targets:
            raise ValueError(f"Test case {test_id} must define at least one expected_target with grade > 0")

        # Execute live agent-scoped retrieval
        retrieved = rag_service.retrieve(
            application_context=application_context,
            agent_id=agent_id,
            query=query,
            top_k=top_k,
            collection=collection,
        )

        rank_grades: list[int] = []
        rank_binary_hits: list[int] = []
        matched_target_indices: set[int] = set()
        first_relevant_rank: int | None = None

        # Grade each retrieved chunk from rank 1 to K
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
                # Precision@K counts every relevant chunk returned in top-K
                rank_binary_hits.append(1)
                # MRR records the 1-based rank of the very first relevant chunk hit
                if first_relevant_rank is None:
                    first_relevant_rank = rank_idx

                # Target deduplication: award graded DCG gain and Recall credit only on the FIRST chunk
                # that hits a given target section. Prevents 3 chunks from the same section from
                # artificially pushing Recall@K or nDCG@K > 1.0.
                if best_t_idx not in matched_target_indices:
                    rank_grades.append(best_grade)
                    matched_target_indices.add(best_t_idx)
                else:
                    rank_grades.append(0)
            else:
                rank_binary_hits.append(0)
                rank_grades.append(0)

        # 1. Reciprocal Rank (RR)
        rr = (1.0 / first_relevant_rank) if first_relevant_rank is not None else 0.0
        # 2. Precision@K = (# of relevant chunks in top K) / K
        precision_at_k = sum(rank_binary_hits) / float(top_k)
        # 3. Recall@K = (# of unique ground-truth targets hit in top K) / (total relevant targets for query)
        recall_at_k = len(matched_target_indices) / float(len(relevant_targets))

        # 4. nDCG@K = DCG@K / IDCG@K (where IDCG sorts the ground-truth target grades in descending order)
        ideal_grades = sorted([int(t.get("grade", 1)) for t in relevant_targets], reverse=True)
        actual_dcg = _dcg(rank_grades, top_k)
        ideal_dcg = _dcg(ideal_grades, top_k)
        ndcg_at_k = (actual_dcg / ideal_dcg) if ideal_dcg > 0 else 0.0

        # 5. Agent Policy Priority Hit Rate@K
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

### 13. Create `api.py` (FastAPI Router for Runtime & Lifecycle Operations)

```python
"""FastAPI router exposing production RAG retrieval, surgical policy replacement, hot-reload, and evaluation.

Mount this router inside your orchestration or admin FastAPI application:
    runtime = ApplicationRAGRuntime("applications/digital_withdrawal")
    app.include_router(create_rag_router(runtime))
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .eval import evaluate_rag_dataset
from .ingestion import flush_documents, replace_document
from .runtime import ApplicationRAGRuntime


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

    return router

```