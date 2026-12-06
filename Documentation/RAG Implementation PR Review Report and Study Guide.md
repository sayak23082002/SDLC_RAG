# RAG Implementation: PR Review Report and Study Guide

*Reviewed 1 Nov 2026 · Scope: `rag/` package, manifest and policy data, Implementation Guide, Run Commands · Method: full read of every file, plus execution of the real code against an in-memory Chroma and a deterministic embedder (details in section A1)*

**Document map.** Part A is the PR review (verdict, blockers, checklists for your three change requests, eval-dataset instructions, my questions). Part B is the teaching guide: every concept behind the pipeline, tied to the exact file and function where it lives in your code.

---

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

---

# Part B: Study Guide, How Your RAG Actually Works

I will teach this the way I would in a classroom: first the idea, then a tiny example you can check by hand, then the exact place in your code where the idea lives. Where something depends on the version of a library and I could not verify it, I say so.

## B0. The big picture in one page

A language model knows only what it saw in training, and it does not know your application. **Retrieval-Augmented Generation (RAG)** fixes that by splitting the job in two: first *retrieve* the few passages of your own documents that are relevant to the question, then *generate* an answer with those passages placed in the prompt. Your repository implements the retrieval half, plus a lot of governance around it.

There are two pipelines, and keeping them apart in your head makes everything else easier.

**Offline pipeline (ingestion), runs when documents change:**

1. Validate the curated pack (hashes, allowed paths, exclusion rules). `validation.py`
2. Split each document into chunks that remember their heading path. `chunking.py`
3. Turn each chunk into a vector (an embedding). `embeddings.py`
4. Store vector, text and metadata in the vector database under a unique ID. `ingestion.py`, `vectorstore.py`

**Online pipeline (retrieval), runs on every agent question:**

1. Check which agent is asking and load its policy. `policy.py`
2. Turn the question into a vector. `embeddings.py`
3. Find the nearest chunk vectors, restricted to what that agent may see. `retrieval.py`, `vectorstore.py`
4. Re-rank with policy and keyword signals, return the top K as evidence. `retrieval.py`

Around these sit the runtime (`runtime.py`: hot reload), the API and CLI (`api.py`, `cli.py`: how humans and orchestrators call it), portability (`portability.py`: backup and restore) and now the evaluation harness (`eval.py`: how you know it is any good).

## B1. Why RAG exists

Three problems motivate it. **Staleness:** model knowledge is frozen at training time, but your SDD changes. **Hallucination:** when a model lacks a fact it tends to produce a fluent guess; grounding the answer in retrieved text gives it something to quote and you something to audit. **Context limits and cost:** you cannot paste 60,000 characters of documentation (your whole corpus) into every prompt for every agent call, and even where you can, long irrelevant context makes answers worse. Retrieval selects the few hundred relevant words.

A consequence that matters for everything below: **the generator can only be as good as what was retrieved.** If the right passage is not in the top K, no prompt trick recovers it. That is why retrieval quality has its own metrics (B12).

## B2. Embeddings: turning meaning into coordinates

An **embedding model** reads text and outputs a list of numbers, a **vector**. Your model, `mxbai-embed-large`, outputs 1,024 numbers per input (`embedding_dimension` in `config.py`). The model was trained so that texts with similar meaning land near each other in this 1,024-dimensional space, and unrelated texts land far apart.

**Analogy.** Imagine a giant map where every sentence has a location. “How is audit data stored?” and “Where are hash-chained audit events persisted?” sit close together even though they share few words. “What colour is the login button?” sits elsewhere. The map has 1,024 axes instead of two, and the axes are not human-readable features; they are whatever the training found useful.

**How the model learned this (intuition).** It was trained on huge numbers of text pairs (a question and a passage that answers it, a title and its article) with a *contrastive* objective: pull the vectors of matching pairs together, push non-matching ones apart. Because of that training, the model is good at *query to passage* similarity, which is exactly what RAG needs. Some retrieval models are trained with a short instruction prefix on the query side; that is why I listed the query prefix as something to test (P-06).

**Three consequences you can see in your code:**

- *Index and query must use the same model.* Vectors from two different models live in unrelated spaces. That is why `portability.py` and the new `collection()` check refuse to mix models or dimensions, and why changing `EMBEDDING_MODEL` requires re-embedding everything.
- *Models have an input limit* (on the order of 512 tokens for this model; verify on the model card). Anything beyond is truncated or rejected, which is one reason documents are chunked.
- *Embedding is the slow, paid step.* It is a network call to Ollama. That is why ingestion batches 32 chunks per call (`embedding_batch_size`), retries transient failures with exponential backoff, and why single query embeddings are cached (`lru_cache`).

## B3. Measuring closeness: dot product, cosine similarity, cosine distance

Given two vectors **a** and **b**, the **dot product** is the sum of element-wise products. The **cosine similarity** divides that by the lengths of both vectors, so it measures only the *angle* between them:

`cos(a, b) = (a · b) / (|a| |b|)`

It ranges from 1 (same direction, same meaning) through 0 (unrelated) to -1 (opposite). Databases usually want a *distance* (smaller is closer), so **cosine distance = 1 - cosine similarity**, ranging from 0 to 2. This is what Chroma returns when the collection uses `"hnsw:space": "cosine"`.

**Worked example in two dimensions** (real embeddings are the same maths with 1,024 numbers):

- a = (1, 0), b = (0.8, 0.6): dot = 0.8, both lengths are 1, so cosine = 0.8 and distance = **0.2** (close).
- a = (1, 0), c = (0, 1): cosine = 0, distance = **1.0** (unrelated).
- a = (1, 0), d = (-1, 0): cosine = -1, distance = **2.0** (opposite).

Your `max_cosine_distance = 0.65` therefore means “discard anything whose cosine similarity to the query is below 0.35”. Is 0.35 a good threshold for this model on this corpus? Nobody can know without measuring, which is why I recommend calibrating it on the eval set rather than trusting the default.

**Why cosine and not straight-line (L2) distance?** For vectors normalised to length 1 the two give the same ranking. For un-normalised vectors cosine ignores magnitude, which usually carries no meaning for text. The reason `hnsw:space` matters is that Chroma's default is L2; if you forget to set cosine, the numbers you compare to 0.65 mean something else entirely.

## B4. Chunking: deciding what one “unit of evidence” is

We do not embed whole documents. A 18,000-character SDD embedded as one vector becomes a blurry average of everything in it, and retrieving it would hand the model the whole document again. We split into **chunks**, each embedded separately, so a question about audit retrieves the audit paragraph.

**The trade-off.** Small chunks are precise (one idea each) but may lose the context needed to understand them. Large chunks keep context but dilute the vector and waste prompt space. There is no universal best size; it depends on the corpus and the questions, which is why it should be tuned on your eval set.

**Your chunker (`chunking.py`), step by step:**

1. Walk the file line by line, tracking a `heading_stack`. A line `## Security` at level 2 truncates the stack to level 1 and pushes “Security”, so the current path might be `Architecture > Security`. Every chunk is stored with this **heading path** as provenance.
2. A fenced code block (three backticks or tildes) toggles `in_fence`; inside it, `# comment` lines are not mistaken for headings. This was one of the Guide’s fixes and it is right.
3. Each heading starts a new **section**. Within a section, lines are packed into a buffer until adding the next line would exceed `chunk_size` (900 characters).
4. When a chunk is emitted, the next chunk starts with a tail of the previous one, the **overlap** (up to 140 characters), snapped to a word boundary by `_snap_overlap`. Overlap exists so a sentence cut at a boundary still appears whole in at least one chunk.
5. A single line longer than the size is hard-split.

**What I measured on your real documents:** 220 chunks, median length 233 characters, 30% shorter than 150 characters. The reason is step 3: a section is a hard boundary, and most of your sections are short, so each becomes its own small chunk and the 900-character limit is rarely reached. The usual remedy is to **merge** neighbouring short sections under the same parent heading until the target size, and optionally to keep the heading text with each part. Another well-known pattern is **parent-child retrieval**: embed small child chunks for precise matching, but return the larger parent section to the model for context.

## B5. Contextual headers: embedding more than the visible text

In `ingestion.py` the text sent to the embedder is not just the chunk body; it is:

`Title: <doc title> | Category: <category> | Section: <heading path>` followed by the body.

While the stored `documents` field keeps only the raw body. Why? A short chunk such as “Retention is 7 years.” is ambiguous alone. With the header, its vector now encodes *which document, category and section* it comes from, so it matches questions about the right topic. This is a cheap, effective technique often called **contextual chunk headers**. The trade-off: header words now influence the vector, so a query that happens to match many header words can pull in weak chunks; measure it with the eval set and with an ablation (header on and off).

## B6. Vector search and HNSW: finding neighbours fast

**The exact way.** Compare the query vector to every stored vector and sort: this is **exact k-nearest-neighbour (kNN)**. Cost is about N times d multiplications. For your 220 chunks of 1,024 dimensions that is roughly 225,000 multiply-adds, microseconds of work. Exact search is perfectly fine at this size.

**The approximate way.** At millions of vectors, exact search becomes too slow, so databases use **approximate nearest-neighbour (ANN)** indexes that return *almost* the true nearest neighbours much faster. The most common is **HNSW (Hierarchical Navigable Small World)**, which Chroma uses.

**How HNSW works, intuitively.** Think of a road network. The bottom layer (layer 0) contains *every* vector, each linked to a handful of near neighbours: local streets. Upper layers contain progressively fewer vectors and longer-range links: highways. To search, you enter at the top layer, greedily hop to whichever linked vector is closer to the query, and when you cannot improve, drop a layer and continue. On layer 0 you explore a small candidate list and return the best results. You visit only a tiny fraction of the vectors.

Three knobs control it (Chroma exposes them as collection settings, for example `hnsw:M`, `hnsw:construction_ef`, `hnsw:search_ef`; exact names and defaults depend on version):

- **M:** how many links each vector keeps. More links mean better recall and more memory.
- **efConstruction:** how hard the index tries while building. Higher is slower to build and usually better.
- **efSearch:** how many candidates to explore at query time. Higher is slower and more accurate.

The word *approximate* is literal: HNSW can miss the true nearest neighbour. **Recall of the index** (not to be confused with Recall@K in the eval) is the fraction of true neighbours it finds.

**Where metadata filters hurt.** Suppose you ask for the 25 nearest vectors but only chunks with `consumer_sdlc_04 = True`. There are three strategies: **post-filter** (search, then drop non-matching; you may be left with fewer than you asked for), **pre-filter** (find the allowed IDs first, then search only them), and **filtered traversal** (walk the graph but only admit allowed nodes). When a filter keeps a very small slice of a large index, traversal can reach few allowed nodes or get stuck, and results degrade or fail. This is the real phenomenon behind your CR2 concern, and it is genuine at large N with selective filters. It is mostly irrelevant at 220 vectors, which is why I asked about your scale (Q4). How Chroma implements filtering internally varies by version; test with your pinned version.

**Teacher’s note on partitions.** One way to avoid filtered-search problems is to give each filter value its own index (a separate collection). You gain clean isolation and cheap per-partition deletion; you pay with one query per partition (the fan-out I measured), and you lose cross-partition scoring unless you merge the results yourself.

## B7. Metadata, filters and per-agent access control

Each stored chunk carries **metadata**: `document_id`, `title`, `heading_path`, `canonicality`, `application_id`, `rag_scope_id`, `module_id`, `version` and more. Metadata lets you filter before ranking (“only chunks this agent may see”) and lets you show provenance after retrieval.

**A Chroma constraint that shaped your design:** metadata values must be scalars (string, integer, float, boolean); lists are not allowed. But a document can have several consumer agents. Your code handles this with two representations:

- `consumer_agents` stored as a JSON string, e.g. `["SDLC-01","SDLC-03"]`, to read back and re-check in Python.
- One boolean flag per agent, such as `consumer_sdlc_04 = True`, built by `consumer_metadata_key()`, to filter on in the database.

A query then carries a filter like `{"$and": [{"application_id": ...}, {"rag_scope_id": ...}, {"consumer_sdlc_04": True}]}`. Operators you use: `$and`, `$in` (value in a list). I verified that every metadata value your ingestion writes is a scalar.

**Defence in depth.** After the database returns rows, `retrieve()` checks again in Python that the agent is in `consumer_agents` and that application and scope match. The second check costs nothing and protects you if a filter is mis-built, which is the right instinct for an access-control boundary. Question Q7 asks whether this boundary is a compliance control, because that raises how strictly it should be tested.

## B8. Partitions and chunk IDs: how CR1 and CR2 work underneath

**Collections as partitions.** In Chroma a *collection* is a separate container with its own vectors, metadata and index. Before CR2 your whole application lived in one collection named `digital_withdrawal`. Now each module gets its own collection named `{base}__{slug}`, for example `digital_withdrawal__security_governance`. Consequences:

- *Deleting or rebuilding one module* touches only its collection. This is what makes surgical flush cheap.
- *Each partition has its own HNSW index*, so a filter that selects one module is trivially selective: it picks an entire index.
- *Queries fan out.* To answer one question the service queries every partition the agent may read and **merges** the results by distance. Merging is only meaningful because every partition uses the same embedding model and the same distance function, which is why the model and dimension guard exists.

**Chunk IDs.** Every stored chunk needs a unique ID, and the ID scheme decides what operations are possible. Yours is:

`DIGITAL_WITHDRAWAL : digital_withdrawal : security_governance : DW-KB-007 : v30b70eba : c0003`

reading as application, scope, module, document, version, chunk number. Properties and trade-offs:

- **Deterministic:** the same chunk always gets the same ID, so `upsert` (insert or overwrite) is idempotent; re-running ingestion does not duplicate anything.
- **Hierarchical:** you can tell where a chunk belongs from the ID alone, which helps logs, evidence citations and debugging.
- **Version in the ID:** old and new versions of a document can coexist briefly, and a delete by metadata (for example on `version`) can target one version. That coexistence is what would make a make-before-break replace safe (CR1-07).
- **Weakness: the ordinal.** `c0003` is a position, not a content identity. If someone inserts a paragraph near the top of a document, every later chunk shifts number. Chunks with the same number now hold different text, which is why the code compares the whole document by content hash and rewrites all chunks when it changes. A content-hash-based ID (a hash of the chunk text) would let unchanged chunks keep their IDs and avoid re-embedding them; it is a worthwhile future optimisation for large documents.
- **Do not use chunk IDs in eval labels:** for the reason just given, they change when the document or the chunker changes (CR3-07, A8).

## B9. Ingestion as reconciliation

A useful mental model: the manifest (`rag_ingestion_manifest.yaml`) is the **desired state** (which documents should be searchable, in what version, with which consumers). The vector store is the **actual state**. `ingest()` is a **reconcile loop** that makes the actual state match the desired state, the same pattern Kubernetes uses. Step by step, per document, in `_ingest_single_document()`:

1. **Validate** the whole pack first (`validate_pack`): required metadata present and typed, the file path inside `docs/` or `knowledge/`, SHA-256 of the file equals `content_sha256` in the manifest (integrity: someone cannot swap a file silently), nothing matches the exclusion register, and every consumer agent has a retrieval policy.
2. **Choose the partition** from `module_id` (falling back to `knowledge_category`) and get or create that collection.
3. **Honour supersession:** delete chunks of any `supersedes_document_ids`. Note that the lookup happens only inside the document’s own partition; a superseded document living in a different partition is untouched by `ingest` and is removed only by an explicit flush or replace.
4. **Compare:** read the existing chunks of this `document_id`. If all of them carry the same `content_sha256`, nothing changed; stop. This is the **content-hash change detection** trick (the hash plays the role of a web ETag). It is why a second `ingest` costs zero embedding calls.
5. **Chunk** the file, **prepend the contextual header**, and **embed in batches**.
6. **Upsert** ids, raw texts, vectors and metadata together.
7. **Delete stale chunks** of the same document whose IDs are no longer produced (the document got shorter).
8. After all documents, **prune orphans**: chunks whose `document_id` is no longer in the manifest at all (document deleted or disabled).

Surgical operations reuse the same pieces: `flush_documents` is steps 3 and 8 on demand for named documents; `replace_document` is flush plus ingest of the new document only. The reason a full rebuild is no longer needed for one changed file is precisely that every step above is scoped by `document_id` and partition.

**Why embed in batches?** Each HTTP call to Ollama has fixed overhead (connection, scheduling). Sending 32 texts per call amortises it. The code also checks that the response contains exactly one vector per input and that every vector has the expected dimension; silently misaligned vectors would corrupt the index with no error, so this check is worth keeping.

## B10. The retrieval pipeline and re-ranking, with a worked example

`RAGService.retrieve()` does the following, in order:

1. **Validate input** (`top_k` positive, query not blank).
2. **Look up the agent’s policy** from `agent_retrieval_matrix.csv`: which documents are *priority* for this agent and the agent’s retrieval goal.
3. **Choose partitions** the agent may read (`_allowed_collections`).
4. **Embed the query** once.
5. **Over-fetch candidates:** `pool = max(top_k x 8, 25)` nearest chunks per partition, subject to the scope and agent filter. Why over-fetch? Because the final ordering is not pure vector distance (step 8); the re-ranker needs depth to promote a slightly farther but more authoritative chunk.
6. **Distance cutoff:** discard candidates with distance above 0.65.
7. **Priority query:** a second query in each partition restricted to the agent’s priority documents, so those documents cannot be crowded out of the pool by non-priority ones. Results are **merged by chunk ID**, keeping the smaller distance.
8. **Score adjustment and sort** (below).
9. **Cut to top K** and return rich evidence objects (text, document, heading path, provenance, distance, relevance score, policy flags).

**The scoring rule.** For each candidate:

`adjusted_distance = distance - bonus`, where `bonus = priority_bonus (0.05 if the document is a priority for this agent) + canonicality_bonus (0.03 canonical_curated, 0.01 curated, 0 otherwise) + 0.15 x lexical_overlap`

Smaller adjusted distance ranks higher. This is a **re-ranking with priors**: start from semantic distance and nudge it using knowledge the vector cannot contain (which sources are authoritative, which the agent is meant to use, whether the literal query words appear).

**Worked example.** Three candidates for one query from agent SDLC-04:

- **Chunk 1:** distance 0.40, not a priority document, `curated`, lexical overlap 0.20. Bonus = 0 + 0.01 + 0.15x0.20 = 0.04. Adjusted = **0.36**.
- **Chunk 2:** distance 0.44, priority document, `canonical_curated`, lexical overlap 0.50. Bonus = 0.05 + 0.03 + 0.15x0.50 = 0.155. Adjusted = **0.285**.
- **Chunk 3:** distance 0.38, not priority, `supporting_curated`, lexical overlap 0.00. Bonus = 0. Adjusted = **0.38**.

Pure vector order would be chunk 3, chunk 1, chunk 2. After re-ranking it is chunk 2, chunk 1, chunk 3: exactly reversed. Is that good? It depends on whether chunk 2 is truly the better answer, which is precisely the question the eval set answers. Note also the relative sizes: the lexical term can contribute up to 0.15, three times the priority bonus. If governance is supposed to dominate, the weights need to reflect it; if relevance should dominate, the bonuses should be small. Tuning them is an empirical task, not a guess.

**Lexical overlap, as implemented.** Tokenise the query with `[a-z0-9_]{2,}`, tokenise heading path plus chunk text the same way, and take (number of query tokens found in the chunk) divided by (number of query tokens). Query “SQLite WAL audit” has three tokens; a chunk containing “sqlite” and “audit” scores 2/3.

## B11. Lexical search, BM25 and hybrid fusion

Embeddings capture meaning but are weak at **exact strings**: identifiers (`AG-00`, `DW-KB-006`), error codes, rare acronyms. Classical keyword search is the opposite: precise on exact terms, blind to paraphrase. Production systems usually run both and combine them: **hybrid search**.

**BM25** is the standard keyword scoring function. For a query term t in document d:

`score(t, d) = IDF(t) x ( tf x (k1 + 1) ) / ( tf + k1 x (1 - b + b x |d| / avgdl) )`

- **tf:** how often t occurs in d. The gain saturates (parameter k1, typically about 1.2 to 2), so the tenth occurrence adds much less than the second.
- **IDF:** inverse document frequency. A word found everywhere carries almost no information: “approval” appears in all 14 markdown files I scanned in your pack. A rare word carries a lot: `AG-00` appears in only 5 of those 14.
- **|d| / avgdl and b:** length normalisation, so long chunks do not win just by containing more words.

Your `_lexical_overlap_score` has none of these three ideas; it is a simple coverage ratio. That is why I called it “BM25-style” only loosely.

**Fusing two ranked lists.** Vector distances and BM25 scores are on different scales, so adding them directly is fragile. **Reciprocal Rank Fusion (RRF)** avoids the problem by using only ranks: `RRF(d) = sum over lists of 1 / (k + rank_in_list(d))`, with k about 60. A chunk ranked 2nd by vectors and 5th by BM25 gets 1/62 + 1/65. RRF needs no weight tuning to be a strong baseline. The difference from your current design is that BM25 becomes a *second source of candidates*, so it can rescue a chunk the embedding missed.

## B12. Evaluating retrieval: the four metrics, derived by hand

You cannot improve what you do not measure. The idea of an **offline evaluation** is: collect representative questions, record which passages *should* be retrieved (the **ground truth**, also called **relevance judgments** or labels), run the system, and score how well its ranking matches the labels. The scores are computed per query and then averaged.

We use one running example. A query has two relevant passages: **A** (grade 3, directly answers) and **B** (grade 2, necessary supporting fact). We ask for K = 5 and the system returns, in order: `X, A, X, B, X` (X means irrelevant).

**Precision@K: of what I returned, how much was useful?** `Precision@K = relevant results in the top K / K`. Here 2 relevant out of 5, so **0.4**. High precision means little noise reaches the model (lower cost, less distraction). It ignores order within the top K.

**Recall@K: of what exists, how much did I find?** `Recall@K = relevant items found in the top K / total relevant items`. Both A and B are found: 2 of 2, so **1.0**. For RAG this is the metric that bounds answer quality, because the generator cannot use a passage you did not retrieve. As K grows, recall never decreases and precision usually does; that is the fundamental trade-off, and why you report several K values.

**MRR (Mean Reciprocal Rank): how quickly do I get the first useful result?** For one query, **reciprocal rank = 1 / (rank of the first relevant result)**. The first relevant result is at rank 2, so RR = **0.5**. MRR is the mean of RR over all queries: if three queries give RR = 1, 0.5 and 0 (nothing relevant found), MRR = 0.5. MRR cares only about the first hit, which suits “one good passage is enough” questions and ignores everything after it.

**nDCG@K: is the ranking good, accounting for graded usefulness and position?** This one has three ideas.

1. **Gain:** a passage’s value is higher for higher grades. Your code uses `2^grade - 1`, so grade 3 is worth 7, grade 2 is worth 3, grade 1 is worth 1.
2. **Discount:** a hit lower down is worth less, divided by `log2(rank + 1)`: rank 1 divides by 1, rank 2 by 1.585, rank 4 by 2.322.
3. **Normalise:** divide the DCG of your ranking by the DCG of the *ideal* ranking so the result lies between 0 and 1.

DCG of `X, A, X, B, X` = 7 / log2(3) + 3 / log2(5) = 4.416 + 1.292 = **5.708**. Ideal order `A, B, ...` = 7 / log2(2) + 3 / log2(3) = 7 + 1.893 = **8.893**. nDCG@5 = 5.708 / 8.893 = **0.642**, which is what the code produced.

Sensitivity is the point of the metric: if the system had returned `A, X, B, X, X` the DCG would be 7 + 3/log2(4) = 8.5 and nDCG would be **0.956**; for `A, B, X, X, X` it would be 1.0. Same documents retrieved, very different quality, and Recall@5 would be 1.0 in all three cases. MRR would be 1.0 for the last two. This is why you track all four: they answer different questions.

**When to look at which.** Recall@K: *are we finding it at all?* Precision@K: *how much noise?* MRR: *is the best passage near the top?* nDCG: *is the whole ranking well ordered, with graded relevance?*

**Limits you must keep in mind.**

- All four metrics are only as good as the labels. Label by content and sample-check with a second reviewer (A8).
- Unlabelled passages count as irrelevant. If the system retrieves a perfectly good passage nobody judged, it is punished; that is why labelling uses pooling.
- Small datasets are noisy; compare configurations on the same queries and keep a held-out test split (A8, Steps 10 and 11).
- Retrieval metrics do not measure the final answer. Once retrieval is solid you would add generation checks such as faithfulness (is the answer supported by the retrieved text) and answer correctness.
- Tuning on the same queries you report on overfits. Tune on `dev`, report on `test`.

## B13. The runtime: hot reload, locks and workers

`ApplicationRAGRuntime` is the long-lived object the API holds. At start it loads and validates the pack, builds a `RAGService`, and remembers a **signature**: SHA-256 hashes of the profile, manifest and policy matrix. Before each retrieval, `reload_if_changed()` recomputes the signature and, if it differs, rebuilds the service. That is **hot reload**: edit the matrix and the next request sees it without restarting.

Three concepts to understand here:

- **Thread safety.** The API server handles several requests at once in threads. If one thread is rebuilding the service while another reads it, the reader could see a half-built object. The simplest cure is a lock, which is what `_lock` does, but it also makes *all* retrievals wait in line (P-02).
- **Copy-on-write (snapshot swap).** The better pattern: build the new service completely off to the side, then replace the single reference `self._service = new` in one atomic step. Readers grab the reference once at the start of a request and use that snapshot; no lock is needed on the read path, and an old request finishes safely on the old snapshot. This also gives you a natural place to implement last-known-good: if building the new service fails, simply do not swap.
- **Threads versus processes.** A worker process has its own memory (its own runtime, its own embedding cache). Running `--workers 4` gives four independent processes. That helps with CPU-bound work and isolates crashes, but state is not shared, which is why a flush executed on one worker does not by itself refresh the routing state of the others. And an embedded `persistent` Chroma uses a local SQLite file that several processes should not open at once, which is why `Run Commands.md` correctly says one worker in that mode.

## B14. Following one question through your code

Agent SDLC-04 asks: “How is audit data persisted?”

1. `POST /v1/rag/retrieve` with `{agent_id, query, top_k}` arrives. `api.retrieve_endpoint` calls `runtime.retrieve(...)`.
2. `runtime.retrieve` calls `reload_if_changed()` (three file hashes), then takes the lock and calls `rag_service.retrieve(...)`.
3. `retrieve` fetches the SDLC-04 policy from `policy_service` and the list of partitions via `_allowed_collections` (11 of 13 for SDLC-04).
4. `embedder.embed([query])` hits the LRU cache; on a miss `_embed_single` calls `_post_batch`, which POSTs to Ollama at `/api/embed` and validates the vector’s length.
5. For each partition: `store.collection(name, create=False)`, then `_query(...)` runs a Chroma `query` with the `$and` filter and `n_results = pool`; then a second query with the added `document_id $in [priority docs]`.
6. Rows with distance above 0.65 are dropped; survivors are merged by ID.
7. For each survivor: Python re-checks agent and scope, computes the lexical score, builds the bonus and `adjusted_distance`, and assembles the evidence dictionary.
8. Sort by `(adjusted_distance, policy_rank, distance)`, cut to `top_k`, remove the internal sort key, return.
9. The API wraps it as `{count, evidence}`.

And ingestion in one line: `cli ingest` or `POST /ingest` goes to `validate_pack`, then `_ingest_single_document` per document (partition, change detection, chunk, header, embed, upsert, stale delete), then the orphan prune.

## B15. Glossary

- **Embedding / vector:** a list of numbers representing meaning.
- **Cosine distance:** 1 minus cosine similarity; 0 means identical direction.
- **Chunk:** the unit of text that is embedded, stored and retrieved.
- **Overlap:** text repeated at chunk boundaries so context is not cut.
- **kNN / ANN:** exact / approximate nearest-neighbour search.
- **HNSW:** a layered graph index for ANN; knobs M, efConstruction, efSearch.
- **Collection:** Chroma’s container of vectors plus metadata plus an index; used here as a partition.
- **Metadata filter (`where`):** a condition that restricts which stored items can match.
- **Upsert:** insert, or overwrite if the ID exists; the basis of idempotent ingestion.
- **Idempotent:** running an operation repeatedly gives the same result as running it once.
- **Content hash:** a SHA-256 fingerprint of a file; changes if and only if content changes.
- **Re-ranking:** reordering candidates with extra signals after the first retrieval.
- **Hybrid search / BM25 / RRF:** keyword plus vector retrieval; the keyword scoring function; the rank-based way to combine lists.
- **Ground truth / qrels:** the labelled relevant passages for each evaluation query.
- **Graded relevance:** relevance on a scale (here 0 to 3) rather than yes or no.
- **Pooling:** judging the union of several systems’ results to avoid label bias.
- **Copy-on-write:** update by building a new copy and swapping the reference.
- **Last-known-good:** keep serving the previous healthy configuration when a new one fails to load.

## B16. Practice exercises (do these to make it stick)

1. **By hand:** with a = (3, 4) and b = (4, 3), compute the cosine similarity and the cosine distance. Would these two pass the 0.65 cutoff? (Answer: dot = 24, both lengths are 5, so cosine = 0.96 and distance = 0.04; they pass easily.)
2. **Chunk statistics:** for each document run `sizes = [len(body) for _, body in chunks(text, 900, 140)]` and print the median and the share under 150 characters. Then try sizes 500 and 1400 and watch how the counts change. Predict the direction first.
3. **Distances in the wild:** on your real stack, run `query` for five questions with `--top-k 20` and read the raw `distance` of the first relevant and first irrelevant result. Where would you draw the cutoff? This is the first draft of calibrating 0.65.
4. **Re-ranking audit:** for ten queries compare the order by raw distance with the final order. How often does the policy bonus change the first result? Which of the two orders would your SME prefer?
5. **Metric intuition:** take the running example in B12 and compute the four metrics for the ranking `B, X, A, X, X`. (Answers: Precision@5 = 0.4; Recall@5 = 1.0; MRR = 1.0; DCG = 3/1 + 7/log2(4) = 3 + 3.5 = 6.5, so nDCG@5 = 6.5 / 8.893 = 0.731. Notice how MRR says “perfect” while nDCG says the order is only fair, because the grade-3 passage is third.)
6. **Failure drill:** with the Chroma server stopped, call `/retrieve`. What does the caller see today, and what should it see? (Link: CR2-08.)

If you would like, I can turn B2 to B12 into an interactive quiz with explanations so you can test yourself, or walk through any section in more depth with extra worked examples.
