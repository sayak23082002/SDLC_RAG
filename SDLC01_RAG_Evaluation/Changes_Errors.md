# Part A: PR Review

## A0. Verdict

**Do not merge yet.** The design direction is sound and the core logic of all three change requests is largely right, but the code as shipped cannot run: two paste errors crash ingestion and every retrieval call. Once those two are fixed, I confirmed that surgical replace, idempotent ingestion and the four metric formulas behave correctly. Beyond the blockers there are production-hardening gaps (non-atomic replace, expiry that takes the whole service down, no API authentication, silent error swallowing) and some design decisions I need you to confirm (section A9).

Scoreboard against your change requests:

- **CR1, surgical flush and replace:** logic correct, blocked by the two crashes, three real design flaws (non-atomic, expiry semantics, orphan on module move).
- **CR2, data separation and per-chunk indexing:** chunk IDs and physical partitions implemented as specified, but in this corpus the partitioning yields 13 collections of one document each, which adds latency without reducing search scope. Needs a decision, not just a fix.
- **CR3, eval pipeline:** MRR, nDCG, Recall@K, Precision@K formulas verified by hand-check. Weaknesses are in what is being measured (document-level, policy-derived labels) and in missing guard rails, not in the arithmetic.

## A1. How I tested, and the limits of that testing

I unzipped the project, read all 17 modules (about 1,900 lines) plus the manifest, policy matrix, schema, runbooks and the 1,561-line Implementation Guide, then ran the real project code against two stand-ins I wrote: an in-memory Chroma client (supports `where` with `$and`/`$in`, cosine distance, upsert/get/delete/query) and a deterministic hashed bag-of-words embedder. Only Chroma and Ollama were faked.

What this can and cannot tell you:

- **Reliable:** crashes, logic errors, ID and partition behaviour, idempotency, replace/flush semantics, metric arithmetic, chunk statistics on your real documents.
- **Not reliable:** anything about semantic quality (the fake embedder is lexical), the real distance distribution (so I cannot judge the 0.65 cutoff), and real Chroma behaviours such as `hnsw:space` handling in your pinned version, filtered-HNSW errors and `list_collections` pagination. I had no network access to install Chroma, so these are flagged **\[UNVERIFIED\]** below and need a run on your side.

There are no tests in the zip (pytest is declared as a runtime dependency, but no test files exist), so there was nothing existing to run.

## A2. Blockers (code does not run as shipped)

**B1 \[FAIL\] `vectorstore.py`: new methods pasted into the wrong class.** The Guide said to change `ChromaStore.collection()` and add `list_scope_collections()`. Both landed inside `class VectorStore(Protocol)` (lines 16 to 43). `ChromaStore` (line 48 onward) still has the old two-line `collection()` and no `list_scope_collections`.

- Observed: `ingest()` writes all 220 chunks into 13 collections, then crashes at the orphan-prune step with `AttributeError: 'ChromaStore' object has no attribute 'list_scope_collections'`.
- Also dead for the same reason: `rebuild`, `inspect`, `flush-doc`, `replace-doc`, `export`, `import`, every `retrieve()`.
- Side effect: the embedding-model and dimension mismatch guard you added is not active, because it sits in the Protocol.
- Fix: move both methods into `ChromaStore`. Leave the Protocol with signatures only (`...` bodies), otherwise a Protocol with real bodies invites exactly this mistake.

**B2 \[FAIL\] `retrieval.py`: `self._documents` is never assigned.** `_allowed_collections()` (line 41) reads it, but `__init__` (lines 25 to 31) never sets it. The Guide asked for `self._documents = documents or []` right after the embedder line; it is missing.

- Observed: `AttributeError: 'RAGService' object has no attribute '_documents'` on the first retrieval, which also breaks `query`, `smoke`, `eval` and the API.
- Fix (one line): `self._documents = documents or []`. A cleaner fix is to stop RAGService depending on the manifest list for routing; see CR2-06.

After patching only these two defects inside my test harness (not in your files), the rest of the flows executed. That is why the checklists below can say what is genuinely right.

## A3. CR1 checklist: surgical flush and replace of one module

**CR1-01 \[PASS\] Flush by `document_id` across all partitions.** `flush_documents()` (ingestion.py:156) deletes using `where={"document_id": {"$in": [...]}}` in each scope collection and reports counts per collection.

**CR1-02 \[PASS\] Replace touches only the module being replaced.** Test: replace `DW-KB-007` with `DW-KB-007-V2`. Result: 18 old chunks flushed, 18 new chunks ingested, no other collection’s chunk count changed, exactly one embedding batch call, no old ID left anywhere. This is the heart of CR1 and it works.

**CR1-03 \[PASS\] Idempotent re-ingest.** Second `ingest()` on unchanged data: 0 updated, 13 unchanged, 0 embedding calls. Change detection is by `content_sha256` per document.

**CR1-04 \[PASS\] Stale-chunk cleanup inside a changed document.** If a document shrinks from 20 to 15 chunks, IDs 15 to 19 are deleted after the upsert (ingestion.py:104 to 106).

**CR1-05 \[PASS\] Manifest and schema support.** `version`, `module_id`, `expires_at`, `supersedes_document_ids` added to the schema as recommended fields and type-checked; `supersedes_document_ids` is honoured at ingestion time.

**CR1-06 \[PASS\] Surfaces.** CLI `flush-doc` and `replace-doc`, API `/documents/flush` and `/documents/replace`, and a hot-reload of the runtime after each change.

**CR1-07 \[FAIL\] `replace_document()` is not atomic (break-before-make).** It flushes the old document first (ingestion.py:202), then embeds the new one. I simulated the embedder going down after the flush: the security partition went from 18 chunks to **0**, the exception propagated, and every agent would now get no security evidence until someone re-runs. For a production knowledge base the order must be reversed: ingest and verify the new version first, then delete the old one. Because chunk IDs contain `document_id` and version, old and new coexist safely during the swap. If you cannot tolerate both being visible briefly, add an `active` metadata flag and flip it after the new version is complete.

**CR1-08 \[FAIL\] Expiry takes the whole service down and never actually removes anything.** Three separate symptoms, all reproduced:

- *At start-up or reload:* `validate_pack()` raises `ValueError` for any enabled document past `expires_at` (validation.py:87 to 96). A single expired document makes `ApplicationRAGRuntime(...)` fail, so **all five agents lose retrieval**, not just the affected module.
- *The remedy path is blocked:* `cli.py` line 78 calls `validate_pack()` before every command, so `flush-doc` and `replace-doc` fail with the same error for the very document you want to flush. The only workaround is to hand-edit `enabled: false` first.
- *While running:* expiry is checked only when the pack is (re)loaded. I set `expires_at` 2 seconds ahead, waited 3 seconds, and the live runtime still returned that document’s chunks. A running service serves expired policy indefinitely, because the reload trigger is a file hash, not the clock.

What I would implement: expired means *treated as disabled* (skip with a warning, never raise); store a numeric `expires_at_ts` in chunk metadata and add `{"expires_at_ts": {"$gt": now}}` to the query filter (Chroma supports numeric comparison operators) so expiry takes effect at query time; plus a scheduled sweeper that flushes expired documents and alerts the owner. Decide what should happen to a module with no valid replacement (see question Q3).

**CR1-09 \[PARTIAL\] Guard against re-ingesting a flushed document.** `replace_document()` does not check that the old IDs are disabled or removed in the manifest. If the old document is still `enabled: true`, the next plain `ingest()` re-embeds it and silently undoes the flush. Either refuse, or disable it automatically.

**CR1-10 \[FAIL\] Orphans when a document moves partitions.** I changed `DW-KB-005` from category `api_interfaces` to module `architecture`. Re-ingest created the chunks in the new partition and left the old ones in the old partition. `pruned_chunks` reported 0 because the prune pass only asks “is this `document_id` active?”, not “is it in the right partition?”. Stale data stays in the store (and in exports and `inspect` counts) forever.

**CR1-11 \[PARTIAL\] Version-only bump is ignored.** If `version` changes but file content does not, the content hash matches and ingestion returns “unchanged” (ingestion.py:55). Chunk IDs and the `version` metadata keep the old value. Decide whether a version bump without content change is legal; if yes, include `version` in the change check.

**CR1-12 \[PARTIAL\] `/documents/onboard` ordering and durability.** It rewrites `rag_ingestion_manifest.yaml` and `agent_retrieval_matrix.csv` first and ingests afterwards. If ingestion fails (Ollama down), the manifest says the new document is live and the old is disabled, but the store has neither: the CR1-07 outage, now persisted on disk. Also: the manifest is rewritten with `yaml.safe_dump` (comments and ordering lost), written non-atomically (a crash mid-write corrupts the file), and protected only by a per-process lock, so two uvicorn workers can lose each other’s update. Also: superseding a priority document does not give the new document priority for those agents unless `priority_for_agents` is passed again; the agent silently loses a priority slot. Fix: ingest first, commit the manifest after success, write via temp file plus `os.replace`, and carry the priority slot over automatically.

**CR1-13 \[PARTIAL\] No last-known-good on reload failure.** I edited a document without updating its `content_sha256` and then called retrieve twice. Both calls raised `SHA256 mismatch`. `reload_if_changed()` retries the failing reload on every request and never falls back to the previous healthy service object that is still in memory. A bad manifest edit becomes a full outage. Catch reload failures, keep serving the previous snapshot, log loudly, and expose the failure on a health endpoint.

## A4. CR2 checklist: data separation and per-chunk indexing

**CR2-01 \[PASS\] Unique, hierarchical chunk IDs.** Format `{application_id}:{rag_scope_id}:{module}:{document_id}:v{version}:c{index:04d}`, for example `DIGITAL_WITHDRAWAL:digital_withdrawal:security_governance:DW-KB-007:v30b70eba:c0000`. Deterministic, parseable, unique across all 220 chunks, and upsert-safe. The same ID is also stored in metadata as `chunk_id`.

**CR2-02 \[PARTIAL\] Version token.** No document in the manifest defines `version`, so every ID currently carries an 8-character content-hash prefix (`v30b70eba`) instead of a human version. That works, but it mixes two meanings (semantic version and hash) in one field. Make `version` a required schema field for production.

**CR2-03 \[PASS\] Physical partitions per module.** `partition_collection_name()` produces `{base}__{slug}`; each document is written to its partition; each collection is created with cosine space. Chroma naming rules are respected by the slug function.

**CR2-04 \[PASS\] Full-scan removal.** The old `col.count()` availability check was removed from retrieval, as intended.

**CR2-05 \[PASS\] Agent-scoped routing plus defence in depth.** Query-time `where` filter on `application_id`, `rag_scope_id` and the per-agent `consumer_*` flag, then the same three checks again in Python after retrieval. Good.

**CR2-06 \[FAIL, design\] The partitioning does not reduce search scope for this corpus.** Measured on your real manifest:

- 13 documents, 13 distinct `knowledge_category` values, so **13 collections holding one document each** (9 to 41 chunks each; 220 chunks total).
- Each agent may read 10 to 13 of those 13 documents: SDLC-01 10, SDLC-02 11, SDLC-03 13, SDLC-04 11, SDLC-05 10.
- Retrieval fans out per collection and runs two queries in each (the normal query and the priority-document query). Observed per user query: SDLC-01 **20** Chroma queries, SDLC-03 **26**, SDLC-04 **22**, executed sequentially.
- Before CR2 this was one search over 220 vectors. Now it is 26 searches over about 17 vectors each, which in `CHROMA_MODE=http` means 26 network round trips.

The partition benefits you wanted (HNSW not degrading under selective filters) appear at large N and with filters that keep a small fraction of the data. At 220 chunks Chroma’s index is trivially fast either way. The operational benefits (surgical flush, isolation) are real and are delivered. So the question is what “module” should mean: a group of related documents (then `module_id` must be set in the manifest, and partitions would be few and larger) or one document per partition (then you have the current behaviour). See Q2 and Q4.

**CR2-07 \[PARTIAL\] Redundant second query per partition.** The priority-document query exists to guarantee priority documents reach the candidate pool. With small partitions the first query already returns everything. Run the priority query once at the end only if the priority documents are underrepresented, or drop it below a size threshold.

**CR2-08 \[FAIL\] `_query()` swallows every exception** (retrieval.py:62 to 63) and returns an empty list. A Chroma outage, a malformed filter, or a filtered-HNSW failure becomes “no evidence found”, which an LLM agent cannot tell apart from “nothing relevant exists”, and it may then answer from its own memory. **\[UNVERIFIED\]** Some Chroma versions raise an error like “Cannot return the results in a contiguous 2D array” when `n_results` exceeds what a selective filtered search can return; your code would silently hide that. Log the exception, let infrastructure errors propagate as 5xx, and return an explicit diagnostic for genuinely empty results.

**CR2-09 \[PARTIAL\] Collection discovery.** `list_scope_collections()` calls `client.list_collections()` on every retrieve and matches by name prefix. Two problems: an extra round trip per request, and a prefix match means a different application whose base name is `digital_withdrawal__beta` would be picked up as part of this scope. Compute partition names deterministically from the manifest and cache them. **\[UNVERIFIED\]** `list_collections()` may be paginated in some Chroma versions.

**CR2-10 \[PARTIAL\] Migration from the old layout.** The base collection `digital_withdrawal` (legacy layout, old chunk IDs) is matched by `list_scope_collections` (name equals base), so after upgrade it would be queried alongside the new partitions and return duplicates in the old schema. The Guide’s `rebuild` handles this, but the migration step is not stated as mandatory anywhere and `rebuild` is exactly the “clear everything” action CR1 wanted to avoid. Document it as a one-time migration.

**CR2-11 \[UNVERIFIED\] Chroma configuration style.** The code sets cosine space through collection metadata (`"hnsw:space": "cosine"`). `pyproject.toml` allows `chromadb>=0.5` with no upper bound. Newer Chroma releases moved index settings to a separate configuration object, and behaviour of `get_or_create_collection(metadata=...)` on an existing collection differs between versions. Pin the version, and add a start-up assertion that reads the collection’s actual distance function back.

## A5. CR3 checklist: RAG evaluation pipeline

**CR3-01 \[PASS\] The four formulas are correct.** Hand-check: ranking `[X, A(grade 3), X, B(grade 2), X]`, relevant set {A, B}. Expected by hand: MRR 0.5, nDCG@5 0.6419, Recall@5 1.0, Precision@5 0.4. The code returned exactly those values. Worked derivation is in Part B, section B12.

**CR3-02 \[PASS\] Graded nDCG done properly.** Gain `2^grade - 1`, discount `log2(rank + 1)`, ideal DCG built from the labelled targets, and a duplicate chunk of an already-credited target earns no extra gain.

**CR3-03 \[PASS\] Good reporting structure.** Per-case metrics, per-agent aggregates, overall aggregates, and the list of retrieved chunks per case, which makes failures debuggable. It evaluates the full `retrieve()` path, so the policy bonuses and the distance cutoff are part of what is measured.

**CR3-04 \[PASS\] Flexible target matching.** A target can pin `document_id`, a `heading_path` prefix, `must_contain` text anchors and an exact `chunk_id`.

**CR3-05 \[FAIL, blocked\] Cannot run** until B2 is fixed (retrieval raises before the first metric is computed).

**CR3-06 \[FAIL, methodology\] The labelling rubric is circular.** The Guide defines grade 3 and 2 as “the document is in `priority_rag_documents` for that agent”. The retriever then gives priority documents a distance bonus. So the eval largely measures agreement with the policy matrix, not relevance: a wrong or stale matrix would still score well. Relevance must be judged from content (does this passage answer the question), and policy alignment should be analysed separately. Also, the Guide’s own template breaks its own rule: the SDLC-04 case labels `DW-SDD-001` as grade 2, but that document is not in SDLC-04’s priority list (I checked the matrix), so the rule would make it grade 1.

**CR3-07 \[PARTIAL\] Document-level labels judged against chunk-level retrieval.** With `heading_path: ""` any of the 41 chunks of the SDD counts as a hit, so a random chunk from the right document scores as success. And the metrics disagree about the unit: Precision counts every matching chunk (duplicates included), Recall counts unique targets. Measured: one relevant document returned as three chunks gives Precision@5 = 0.6 although only one relevant item exists. Pick one unit, the section (document plus heading path), and use it for all four metrics.

**CR3-08 \[PARTIAL\] Greedy target assignment.** A chunk that matches two targets is credited to the highest-grade one even if that target was already matched, so the second target may never be credited. Reproduced (Recall 0.5 where 1.0 is arguable). Assign each chunk to the best *unmatched* target.

**CR3-09 \[FAIL\] No dataset validation.** A mistyped `document_id` silently scores zero (I tested `DW-KB-0O7`). Nothing checks that the label exists in the manifest, that the agent is permitted to read it (otherwise the label is unreachable by construction), or that the dataset’s `application_id`, `rag_scope_id` and `dataset_version` match the running system.

**CR3-10 \[FAIL\] Cannot express negative cases.** `eval.py:70` rejects any case without a positive target. You therefore cannot test “this question has no answer in the corpus, return nothing” or “agent X must never receive document Y”, although your own smoke-test document lists such negative checks.

**CR3-11 \[PARTIAL\] Precision@K denominator.** It divides by K, not by the number of results returned, so a retrieval that returns only 2 results because of the distance cutoff is penalised. That is defensible but must be a documented decision; also report the average number of results and the empty-result rate.

**CR3-12 \[MISSING\] Reporting needed for decisions.** One K per run (no K sweep at 1, 3, 5, 10), no confidence intervals, no stored baseline with a regression gate (non-zero exit code when a metric drops), no breakdown by query type, and no ablation runs. The three scoring heuristics you added (lexical weight 0.15, priority bonus 0.05, distance cutoff 0.65) are untested guesses until you compare vector-only against vector plus lexical against vector plus lexical plus policy.

**CR3-13 \[FAIL, security\] `/v1/rag/eval` takes a free-form `dataset_path`.** Anyone who can reach the API can make the server read any `.json` or `.yaml` path it can access (and read error messages from it), and trigger an expensive run. Accept only a dataset name from an allow-listed directory, and put it behind admin authentication.

**CR3-14 \[PARTIAL\] Labels break when you use CR1.** Targets reference `document_id`. After `DW-KB-007` is replaced by `DW-KB-007-V2`, every label pointing at the old ID scores zero. Label against a stable logical identity (module plus heading anchor), or keep `document_id` stable across versions and bump only `version`.

## A6. Production hardening (outside the three CRs, but needed before production)

**P-01 \[FAIL\] No authentication or authorization on any endpoint.** `/documents/flush`, `/documents/replace`, `/ingest` (with `rebuild`), `/documents/onboard` (writes files into the pack), `/runtime/reload` and `/eval` are all open. Add API-key or JWT authentication with scopes, split admin routes from the read-only `/retrieve`, rate-limit, and write an audit record for each admin action (consistent with the hash-chained audit your application already values).

**P-02 \[FAIL\] A global lock serialises all retrieval.** `ApplicationRAGRuntime.retrieve()` holds `_lock` across the Ollama embedding call and every Chroma query (runtime.py:62). FastAPI runs sync handlers in a thread pool, so concurrency exists, but the lock collapses it to one request at a time per worker. Separately, `reload_if_changed()` reads and SHA-256-hashes three files on every request. Replace with copy-on-write: build a new service object, swap the reference atomically, let readers use a local reference without locking, and check `mtime` or poll every few seconds.

**P-03 \[PARTIAL\] Multi-worker coherence.** Each uvicorn worker keeps its own runtime and embedding cache. A flush on one worker does not refresh the in-memory manifest used for routing on the others until a file changes. Keeping `persistent` mode at one worker is correct and well explained in `Run Commands.md`. One correction to that note: handlers are I/O-bound (HTTP calls release the GIL), so the real throttles are the lock in P-02 and the sequential fan-out in CR2-06, not the GIL.

**P-04 \[PARTIAL\] Dependencies.** `httpx` and `uvicorn` are used but not declared; `requests` is declared and still imported in `embeddings.py:6` but unused; `pytest` sits in runtime dependencies; `chromadb` is unpinned; no lockfile is in the zip.

**P-05 \[PARTIAL\] API hygiene.** `app = create_app()` runs at import time (api.py:307), so merely importing the module opens Chroma and parses the manifest, which hurts tests and tooling. Imports are duplicated (lines 17 to 22). Only `ValueError` maps to HTTP 400, so an embedding outage becomes a raw 500. There is no `/health` or `/ready` endpoint, and the onboard endpoint has no size limit on the markdown body. Path validation on onboard (no absolute paths, no `..`, `.md` only, `docs/` or `knowledge/` prefix) is good.

**P-06 \[PARTIAL\] Embedding client.** Positive: pooled `httpx.Client`, retries on 429/502/503/504 and connection errors with exponential backoff, count and dimension validation, micro-batching, a small LRU cache for repeated queries. Gaps: the client is never closed, and the retrieval model’s recommended query prefix is not applied (**\[UNVERIFIED\]**: check the `mxbai-embed-large` model card and test it with the eval set, because asymmetric retrieval models are often trained with an instruction prefix on the query side).

**P-07 \[PASS\] Portability.** I executed it: export produced 220 records across 13 partitions, import into an empty store restored 220 records with identical IDs and the embedding-model metadata, and `rebuild` without `--confirm-collection` is correctly refused.

**P-08 \[PARTIAL\] Chunk quality.** Measured on your real documents: 220 chunks, median 233 characters against a 900-character target, and 66 chunks (30%) under 150 characters. Every heading becomes a hard boundary and small sections are never merged, so the configured chunk size is barely used and many chunks are short fragments. The title/category/section header you prepend before embedding mitigates this, but merging adjacent small sections under the same parent until about the target size usually improves retrieval. Minor: the fence closer ignores the opener’s length (a four-backtick fence closed by three backticks).

**P-09 \[PARTIAL\] Retrieval scoring heuristics.** The “lexical/BM25-style” score is set overlap divided by the number of query tokens: no IDF weighting, no length normalisation, no stop-word removal, so “the”, “how” and “is” count as evidence. Its maximum bonus (0.15) is three times the entire priority bonus (0.05), so it can overrule the governance signal you built the matrix for. It also re-ranks only candidates the vector search already found; it can never rescue a chunk the embedding missed. For exact identifiers like `AG-00` or `DW-KB-006` use real BM25 (or SQLite FTS5) as a second candidate source and fuse by rank (reciprocal rank fusion), then tune on the eval set.

**P-10 \[MISSING\] Tests, docs.** No test files; `RUNBOOK.md` and `Run Commands.md` do not describe `flush-doc`, `replace-doc`, `eval`, partitions or expiry; the Guide still uses `your_package.cli` as a placeholder.

## A7. Suggested fix order

**P0, before anything else (minutes):**

1. Move `collection()` and `list_scope_collections()` into `ChromaStore`; reduce the Protocol to signatures.
2. Add `self._documents = documents or []` in `RAGService.__init__`.
3. Re-run `ingest`, `smoke --all-agents`, `replace-doc`, `export`/`import` on a real Chroma and real Ollama (my results come from fakes).

**P1, before production:**

4. Make replace make-before-break (CR1-07).
5. Make expiry non-fatal and effective at query time; unblock the CLI/API flush path (CR1-08).
6. Stop swallowing exceptions in `_query()` (CR2-08); keep last-known-good on reload failure (CR1-13).
7. Authentication on the API and a safe `/eval` (P-01, CR3-13).
8. Remove the global lock; copy-on-write reload (P-02).
9. Declare and pin dependencies, including `chromadb` (P-04, CR2-11).

**P2, design decisions (need your answers in A9):**

10. What “module” means and how many partitions you really want (CR2-06, CR2-07, CR2-09).
11. Section-level, content-based eval labels with negative cases and validation (CR3-06 to CR3-10, CR3-14).
12. Chunk merging; real BM25 plus rank fusion; calibrate the distance cutoff and bonuses on the eval set (P-08, P-09).

**P3, hygiene:** orphan prune across partitions (CR1-10), version-only bumps (CR1-11), onboard ordering and atomic manifest writes (CR1-12), tests, doc updates, lint.

The two blocker fixes in code:

```python
# vectorstore.py: the methods belong on ChromaStore, not on the Protocol
class ChromaStore:
    def collection(self, name, create=True, metadata=None):
        if create:
            merged = {"hnsw:space": "cosine", **(metadata or {})}
            col = self.client.get_or_create_collection(name=name, metadata=merged)
            existing = getattr(col, "metadata", None) or {}
            for key in ("embedding_model", "embedding_dimension"):
                if metadata and key in metadata and key in existing and existing[key] != metadata[key]:
                    raise ValueError(f"Collection {name!r} {key} mismatch")
            return col
        return self.client.get_collection(name=name)

    def list_scope_collections(self, base_collection):
        prefix = f"{base_collection}__"
        names = [getattr(c, "name", str(c)) for c in self.client.list_collections()]
        return sorted(n for n in names if n == base_collection or n.startswith(prefix))

# retrieval.py, RAGService.__init__, after the embedder line
self._documents = documents or []
```

## A8. Instructions for building the evaluation dataset

You said the data is not collected yet. These instructions replace Part 3 of the Implementation Guide, whose grading rule is circular (CR3-06). Follow them in order.

**Principle.** The dataset answers one question: *for a realistic query from a given agent, which passages of the corpus should a perfect retriever return, and how useful is each?* Every label must come from reading the passage, never from the policy matrix.

**Step 1. Freeze the corpus.** Record the SHA-256 of `rag_ingestion_manifest.yaml` (and tag the repo). Store it in the dataset as `corpus_version`. Metrics are only comparable between runs on the same corpus version.

**Step 2. Build the label sheet.** Dump one row per chunk for the SME: `document_id`, `heading_path`, `chunk_index`, the first 200 characters. Use exact `heading_path` strings from the store so the labels match what retrieval returns.

```python
rows = col.get(include=["metadatas", "documents"])   # per partition collection
for m, d in zip(rows["metadatas"], rows["documents"]):
    print(m["document_id"], m["heading_path"], m["chunk_index"], d[:200].replace("\n", " "))
```

**Step 3. Collect queries.** Target about 20 cases per agent, so roughly 100 in total (60 is the minimum I would trust). Sources, best first: (a) real queries from the orchestrator logs; (b) the ten smoke tests R01 to R10 in `runbook/SDLC01_SDLC02_RETRIEVAL_SMOKE_TESTS.md`, converted from “at least one of these documents in the top 3” to section-level labels; (c) each agent’s `knowledge_needed` and `retrieval_goal` text from the matrix; (d) questions written by an SME while reading each section; (e) LLM-generated questions per section, always human-verified, and capped at about a quarter of the set because generated questions share vocabulary with their source passage and inflate scores.

**Step 4. Stratify by query type.** For 100 cases: about 35 single-section factual; 20 multi-section (needs two or three passages, which is what tests Recall); 15 paraphrase with no shared keywords (tests the embedding); 10 exact-identifier or keyword (`AG-00`, `DW-KB-006`, `SHA-256`, which tests the lexical path); 10 broad or vague; 10 negative or isolation (see Step 7). Tag each case with `query_type` so you can report metrics per type.

**Step 5. Label by content, with this rubric** (one SME labels everything; a second reviewer independently labels at least 20%):

- **Grade 3:** the passage alone answers the question.
- **Grade 2:** the passage contains a necessary part of the answer or a key supporting fact.
- **Grade 1:** related background that helps but is not needed.
- **Not listed:** irrelevant.

Compute agreement on the double-labelled sample (Cohen’s kappa; aim for 0.6 or higher). If lower, tighten the rubric and relabel disagreements. Do not use priority-document membership to decide any grade.

**Step 6. Pool candidates so you do not only label what the system already finds.** For each query, take the union of the top 20 from several configurations (vector-only, with lexical, with policy bonus) plus whatever the SME finds by reading. The SME judges the union. Passages nobody judged are treated as irrelevant, so labelling only the current top 5 biases the set toward the current system.

**Step 7. Add negative and isolation cases** (about 10%). *No-answer:* queries the corpus cannot answer (for example a feature the baseline does not have); expected result is nothing above the cutoff. *Isolation:* a query whose best answer lives in a document that agent is **not** permitted to read; list that document under `must_not_retrieve`. *Scope leakage:* the negative checks already written in your smoke-test file.

**Step 8. Write the dataset.** Recommended schema (an improvement on the Guide’s template; the extra fields need the `eval.py` changes listed below). IDs below are real; the headings and grades are placeholders that the SME must fill after reading.

```json
{
  "dataset_version": "0.1",
  "corpus_version": "<sha256 of manifest at labeling time>",
  "application_id": "DIGITAL_WITHDRAWAL",
  "rag_scope_id": "digital_withdrawal",
  "default_top_k": 5,
  "split": "dev",
  "test_cases": [
    {
      "test_id": "EVAL-SDLC02-007",
      "agent_id": "SDLC-02",
      "query_type": "multi_section",
      "query": "What current data, persistence and audit constraints are relevant to new requirements?",
      "expected_targets": [
        {"document_id": "DW-KB-006", "heading_path": "<exact path>", "must_contain": ["SQLite"], "grade": 3},
        {"document_id": "DW-KB-007", "heading_path": "<exact path>", "must_contain": ["SHA-256"], "grade": 2}
      ],
      "must_not_retrieve": [],
      "expect_empty": false,
      "labeled_by": "<initials>",
      "labeled_on": "<date>"
    },
    {
      "test_id": "EVAL-SDLC05-NEG-001",
      "agent_id": "SDLC-05",
      "query_type": "negative",
      "query": "<question about a capability the baseline does not have>",
      "expected_targets": [],
      "must_not_retrieve": [],
      "expect_empty": true
    }
  ]
}
```

I checked that `SQLite` appears in `DW-KB-004`, `DW-KB-006`, `DW-KB-012` and the SDD, and `SHA-256` in `DW-KB-006`, `DW-KB-007` and the SDD, so these anchors are valid but not unique; combine them with `heading_path`. Prefer `must_contain` anchors and heading paths over `chunk_id`: chunk IDs change whenever a document is re-chunked or versioned.

**Step 9. Validate before use.** A validator should fail the dataset if: a `document_id` is not enabled in the manifest; the agent is not in that document’s `consumer_agents`; a `heading_path` or `must_contain` anchor matches no chunk; a case has no positive target and is not marked `expect_empty`; `corpus_version` does not match the running manifest; two cases share a `test_id`.

**Step 10. Split and use it honestly.** Randomly assign about 60% to `dev` and 40% to `test`, stratified by agent and query type. Tune the distance cutoff, lexical weight, priority bonus, chunk size and overlap on `dev` only. Report final numbers on `test` once. Never tune against `test`.

**Step 11. Interpret with statistics in mind.** With about 100 cases and per-query scores that vary by 0.3 to 0.4, the standard error of a mean metric is roughly 0.03 to 0.04. Differences between two configurations smaller than about 0.06 to 0.08 are within noise unless you compare the same queries pairwise. Report K = 1, 3, 5, 10, and per query type. Set targets from a measured baseline and then gate regressions in CI; I will not invent absolute thresholds before you have a baseline.

**Step 12. Maintain it.** Whenever a document is flushed or replaced (CR1), re-map the labels pointing to it. Keep old dataset versions, and re-run the eval after every change to chunking, embedding model, scoring weights or corpus.

**Changes `eval.py` needs for all of this:** section-level matching used consistently by all four metrics; best-unmatched assignment; `recall_min_grade` (compute Recall over grades 2 and 3 only, nDCG over all); support for `expect_empty` and `must_not_retrieve`; the validator from Step 9; K sweep; confidence intervals; baseline file with a non-zero exit code on regression; `dev`/`test` split flag; a restricted `/eval` endpoint.

## A9. Questions I need answered, and files I would like to see

I did not assume answers to these; each changes what I would recommend.

- **Q1. What does “policy” mean in CR1?** I read it as “a curated knowledge document such as `DW-KB-007`”. If you also mean the agent retrieval matrix, or an external business policy that carries its own expiry date, the design differs.
- **Q2. What is a “module”?** Is it one document, or a group of related documents that expire and are replaced together? Today each of the 13 documents is its own category and therefore its own partition.
- **Q3. Expiry behaviour.** When a document passes `expires_at` and no replacement is approved yet, should agents stop receiving it immediately (and lose that knowledge), keep receiving it with a warning flag, or keep it until someone confirms? Who is notified and who owns the flush? Must superseded versions be retained (inactive) for audit?
- **Q4. Scale and latency.** Expected number of applications, documents and chunks in 6 and 12 months; expected requests per second; your p95 latency target. This decides whether physical partitions are worth their fan-out cost.
- **Q5. Deployment.** Chroma `persistent` or `http`; number of API workers; Ollama on the same host or remote, and GPU or CPU; the exact `chromadb` version.
- **Q6. What do the agents actually send as queries?** Short questions, long paragraphs derived from a Change Request, or the matrix `knowledge_needed` text? This determines the query mix in the eval set and whether queries should be rewritten before embedding.
- **Q7. Is `consumer_agents` a security boundary or a relevance filter?** If it is a compliance control, retrieval isolation needs tests as strict as authentication tests and enforcement should be server-side only.
- **Q8. Labelling capacity.** Who is the SME, how many hours can they give, and is a second reviewer available?
- **Q9. Do you plan to onboard more applications into the same Chroma?** It affects collection naming and the prefix-collision risk in CR2-09.

**Files that would help:** the `.env` actually used in production (secrets redacted); a lockfile or `pip freeze` (especially `chromadb`); the orchestrator code that calls `/v1/rag/retrieve` and consumes evidence; a sample of real agent queries or logs; the Git diff or branch for this PR (the zip is a flat snapshot, so I cannot see what changed relative to the previous baseline); and the Chroma deployment configuration (docker-compose or equivalent).
