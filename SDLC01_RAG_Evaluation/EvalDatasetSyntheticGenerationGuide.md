# Building the RAG Evaluation Dataset Synthetically with an LLM

**Project:** Digital Withdrawal RAG (`sel-sdlc-rag`) · **Applies to:** `eval.py` metrics MRR, nDCG@K, Recall@K, Precision@K
**Companion to:** the PR review report (section A8 gave the short version; this file is the full procedure)

---

## 0. What you get from this guide

A complete, ordered procedure to generate the evaluation dataset with an LLM provider, and a precise rule for **which portion of the data is used for what**. The dataset has three layers that people often confuse; keep them separate:

| Layer | Question it answers | Values |
|---|---|---|
| **Split** (who may use it, and when) | *Is this case allowed to influence my tuning decisions?* | `dev`, `test`, `gold`, `gate` (+ a `ci_smoke` flag on a subset of `dev`) |
| **Query type** (what skill it probes) | *Which part of the retriever is being exercised?* | `single`, `paraphrase`, `identifier`, `multi`, `broad`, `long_cr`, `negative`, `isolation` |
| **Label source** (how trustworthy the answer key is) | *Who or what decided what is relevant?* | `source` (the passage the question was written from), `pooled_judge` (LLM judged), `human` |

Every case carries all three. Sections 3 and 8 define them; section 9 is the one-page "which portion is used for what" protocol.

---

## 1. Read this first: what synthetic data can and cannot do

Synthetic (LLM-written) evaluation data is a good **bootstrap**: it gives you hundreds of labelled queries in days instead of weeks. It is not a substitute for real agent queries. Known weaknesses, and the control built into this procedure for each:

| Weakness | Why it happens | Control in this guide |
|---|---|---|
| **Lexical leakage (inflated scores)** | A question written while looking at a passage reuses its words, so even weak retrievers find it. | Overlap filter (§6.5), banned-term paraphrase set (§6.4), `gold` human set to measure the inflation gap (§10.4). |
| **One-passage bias** | The LLM only knows the passage it was shown, so only that passage is labelled relevant; other passages that also answer are counted wrong. | Pooled LLM judging of many candidate passages (§6.6). |
| **Circular self-grading** | If the same model writes and grades, it agrees with itself. | Generator and judges are different model families (§5.2). |
| **Retriever-shaped labels** | If you only judge what *your* system retrieved, labels favour your system. | Pool from several independent candidate sources, including a non-embedding source (§6.6). |
| **Unrealistic query style** | LLM questions are cleaner and longer than real ones. | Styles `keywords`, `instruction`, `long_cr`; replace with real agent logs when available (§12). |
| **Label errors** | The LLM can be wrong. | Programmatic verification of every quote and anchor, plus human review of 100% of `test` (§7). |

**Rule of thumb:** treat synthetic scores as *relative* (is configuration B better than A?), not *absolute* (is the system 0.8 good?). Absolute quality needs the `gold` set and real queries.

**Data governance (check before step 1).** Your manifest marks documents `sensitivity: synthetic_or_masked` and `synthetic_only: true`. Confirm that your organisation's policy allows sending those documents to the chosen external provider, that the provider's data-retention and "no training on your data" terms are acceptable, and send only documents the manifest marks synthetic or masked. Never send `.env`, runtime databases or anything excluded by `exclusion_register.csv`.

---

## 2. Your corpus, measured (this decides how big the dataset can honestly be)

Measured on the pack you uploaded, using your own chunker so `heading_path` strings match what retrieval returns:

| Quantity | Value |
|---|---|
| Documents / chunks | 13 / 220 |
| Distinct **passages** (document + heading path; the labelling unit) | **208** |
| Passages ≥ 150 characters | 142 |
| Passages ≥ 250 characters | **81** |
| Passages ≥ 400 characters | 43 |
| `(root)` passages (text before the first heading; no heading context) | 13, exclude as question sources |
| Eligible sources per agent (≥ 250 chars, permitted) | SDLC-01 **65**, SDLC-02 **68**, SDLC-03 **81**, SDLC-04 **69**, SDLC-05 **68** |
| Passages the agent may **not** read (isolation sources, ≥ 250 chars) | SDLC-01 16, SDLC-02 13, **SDLC-03 0**, SDLC-04 12, SDLC-05 13 |
| Passages with identifier-like tokens (≥ 150 chars) | 50 (85 distinct identifiers, e.g. `AG-09`, `AG-14`, routes, `DW-SDD-001`) |

Consequences you must accept:

1. **There are only about 81 good source passages**, shared across agents. A 135-question positive set therefore uses each passage about 1.7 times. Cap it at **3 questions per passage**.
2. **SDLC-03 can read every document, so it has no isolation cases.** Isolation is tested through the other four agents.
3. **Short sections are under-represented** if you only sample ≥ 250 characters. To avoid biasing the set towards long sections, allow up to **25% of `single` questions** to come from the 150–249 character range (142 passages qualify).
4. **The test split will be small** (about 54 positives). Differences smaller than roughly 0.08–0.10 between two configurations are within noise (§10.5). This is a property of a 13-document corpus, not a flaw of the method.

---

## 3. Dataset anatomy: every set, its size, its purpose

### 3.1 Target counts (per agent and total)

| Query type | Per agent | × 5 agents | What it is |
|---|---|---|---|
| `single` | 12 | 60 | One question answered by one passage |
| `paraphrase` | 4 | 20 | Same, but written with *different vocabulary* from the passage |
| `identifier` | 3 | 15 | Contains an exact identifier (`AG-09`, an API route, a doc ID) |
| `multi` | 4 | 20 | Needs 2–3 passages together |
| `broad` | 2 | 10 | Under-specified exploratory request |
| `long_cr` | 2 | 10 | Paragraph-length, change-request-style query *(provisional, see Q5 in the review)* |
| **Positive subtotal** | **27** | **135** | |
| `negative` | 3 | 15 | Looks in-domain; the corpus cannot answer it |
| `isolation` | 3 (0 for SDLC-03) | 12 | Best answer lives in a document this agent may not read |
| `gold` (human-written) | 4 | 20 | 10 converted smoke tests R01–R10 + 10 SME-written |
| **Total** | | **182** | |

### 3.2 Which set is for what (summary; full protocol in §9)

| Set | n | Split | Label source | Human-verified | Purpose in one line |
|---|---|---|---|---|---|
| Positives (all 6 types) | 135 | 81 `dev` / 54 `test` | source + pooled_judge | 100% of test, ~20% of dev | Measure MRR, nDCG, Recall, Precision |
| `ci_smoke` | 20 | subset of `dev` | as above | yes | Fast regression check on every PR |
| Negatives | 15 | 9 `dev` / 6 `test` | none (expect empty) | 100% | Calibrate the distance cutoff; measure "knows when it doesn't know" |
| Isolation | 12 | `gate` | none (must-not-retrieve) | 100% | Zero-tolerance access-control regression gate |
| Gold | 20 | `gold` | human | n/a (human-made) | Independent truth; detects synthetic inflation; never tuned on |

---

## 4. Pipeline overview

```
 0 Freeze & governance      ──► corpus_version = SHA-256 of manifest
 1 Build passage inventory  ──► 208 passages with stable passage_id
 2 Persona cards            ──► one per agent, built from agent_retrieval_matrix.csv
 3 Sampling plan            ──► which passage × agent × query_type gets generated
 4 Generate queries (LLM G) ──► JSON with answer_span + anchors
 5 Programmatic filters     ──► drop copies, fabricated quotes, duplicates
 6 Label expansion          ──► pool candidates, grade with LLM judges (J1, J2)
 7 Negatives & isolation    ──► special generation + long-context verification
 8 Human verification       ──► 100% test/negatives/isolation, ~20% dev
 9 Assemble JSON            ──► schema in §8
10 Grouped split            ──► dev / test / gate / gold, no passage in two splits
11 Validate + sanity runs   ──► validator, oracle, random, lexical baseline, gold-vs-synthetic gap
```

Do the stages in this order. Stages 0–3 and 5, 9–10 are deterministic code (provided and tested in the appendix); 4, 6, 7 call the LLM; 8 is people.

---

## 5. Stage 0: freeze, governance, provider setup

### 5.1 Freeze

1. Tag the repository. Compute `corpus_version = sha256(rag_ingestion_manifest.yaml)`; the helper `build_inventory()` returns it.
2. Do not change any document while labelling. If a document changes later, regenerate the labels that point to it (§11).

### 5.2 Which models, with what settings

Use three roles. The rule that matters: **the generator and at least one judge must be different model families.**

| Role | Job | Temperature | Output format | Notes |
|---|---|---|---|---|
| **G** Generator | Writes queries (stages 4, 7) | 0.7–0.9 (diversity) | JSON | Strongest model you can afford; quality of questions is the ceiling |
| **J1** Judge A | Grades (query, passage) on 0–3 | **0** | JSON, `reason` before `grade` | Different family from G |
| **J2** Judge B | Second opinion | **0** | same | Different from G, ideally different from J1 |
| **V** Corpus verifier | Reads the whole permitted corpus (about 15–20k tokens) to decide answerability | **0** | JSON | Needs a long-context model; used for negatives, isolation, multi |

General settings: structured/JSON output mode if the provider offers it (otherwise the parser in the appendix strips code fences); `max_tokens` about 1,200 for generation and 400 for judging; retry 3 times with exponential backoff on 429/5xx; respect rate limits; set a seed if supported and record it if not.

### 5.3 Reproducibility ledger (do not skip)

Append one JSON line per LLM call to `llm_ledger.jsonl`: `stage`, `prompt_version`, `model`, `temperature`, `seed`, SHA-256 of the input, raw output, timestamp, provider response ID. Keep the prompts in Git with a version string (`gen_single_v1`). Without this you cannot explain or reproduce a number later.

---

## 6. Stages 1–7 in detail

### 6.1 Stage 1: passage inventory

Run `build_inventory(pack_dir)` (appendix). It re-uses *your* `chunks()` so each passage's `heading_path` is exactly what the store holds, merges the chunks of one heading into one **passage**, and assigns `passage_id = "<document_id>::<8-char hash of heading_path>"`. Save it as `passages.jsonl`. This file is the **single source of truth** for labels: targets reference `passage_id`, never `chunk_id` (chunk IDs change whenever a document is re-chunked or re-versioned).

Exclude from sources: `(root)` passages, passages under 150 characters, and any document disabled in the manifest.

### 6.2 Stage 2: persona cards

Build one card per agent from the matrix row (do not hand-write; the matrix is the source of truth):

```
Agent id: SDLC-04
Role: Backend / API Design
Receives as direct input: Approved SDLC-03 output
Knowledge it needs: API routes/models, orchestration, data schema, security, RAG, deterministic controls and execution gates.
Goal when retrieving: Produce backend/API/component changes that preserve business and governance invariants.
```

The card makes questions sound like what that agent would ask rather than generic trivia.

### 6.3 Stage 3: sampling plan (what to generate)

For each agent, in this order:

1. Take the agent's **eligible** passages (permitted, ≥ 250 chars; plus ≤ 25% from the 150–249 range for `single`).
2. **Cover every document.** Each of the 13 documents must be the primary source of at least 6 cases across the whole dataset. Large documents (the SDD has 31 passages) must not dominate: sample proportionally to passage count but with that floor.
3. **Cap reuse:** at most 3 cases per `passage_id` across all agents.
4. Assign quotas from the table in §3.1 using a seeded random sample (`random.Random(13)`), so the plan is reproducible.
5. Pick source passages per type:
   - `identifier`: only passages containing a curated identifier. Use an allow-list, not a loose regex: `AG-\d{2}`, `DW-KB-\d+`, API routes listed in `DW-KB-005`, table names, environment variables. (A loose regex also matches prose such as `/risk/decision/execution`; filter those out by hand.)
   - `multi`: pick a primary passage, then 1–2 *related* passages the same agent may read (adjacent in the same document, or a passage from another document that shares a topic). Verify relatedness in §6.7.
   - `broad`: choose passages whose heading is a topic ("Security", "Audit"), not a detail.
   - `paraphrase`: any eligible passage with at least 8 distinct content words.

Write the plan to `plan.jsonl` (`case_id`, `agent_id`, `query_type`, `primary_passage_id`, `extra_passage_ids`). Nothing is sent to the LLM until the plan exists.

### 6.4 Stage 4: generate queries (LLM G)

One call per plan row. The **user prompt contains only what the task needs**; the generator must not see the retrieval system or other cases. All prompts below use `{{placeholders}}` filled by code. Every prompt demands JSON only.

**Common system prompt (all generation prompts):**

```
You are helping build a test set for a retrieval system. You write the messages that an automated
software-engineering agent would send to a knowledge base about an existing business application.
You never answer the messages. You output a single JSON object and nothing else.
```

**Prompt `gen_single_v1` (type `single`)**

```
AGENT
{{persona_card}}

PASSAGE (the only source for this task)
Title: {{document_title}}
Text: """{{passage_text}}"""

TASK
Write {{n}} different queries this agent might plausibly send, whose best answer is in the PASSAGE.

RULES
1. Each query must make sense on its own. Never write "this document", "the passage" or "above".
2. Do not copy more than 3 consecutive words from the passage. Use the wording an engineer would use.
3. Use these styles, one per query, in this order: {{styles}}
   question    = a natural question
   instruction = an imperative request such as "List ..." or "Explain ..."
   keywords    = 3 to 8 words, no grammar, like a search box
4. Ask only for facts the PASSAGE actually states.
5. For each query return:
   answer_span = an EXACT substring (max 200 characters) copied from the PASSAGE that answers it
   anchors     = 1 to 3 short EXACT strings from the PASSAGE (names, identifiers, numbers) that any
                 correct retrieved text must contain

Return exactly: {"queries":[{"query":"...","style":"...","answer_span":"...","anchors":["..."]}]}
```
Use `n = 2` and keep the best one, or `n = 1` per plan row; 2 gives the filters something to reject.

**Prompt `gen_paraphrase_v1` (type `paraphrase`)**: same as above, plus these rules (the code computes `{{banned_terms}}` with `banned_terms(passage)`):

```
6. You MUST NOT use any of these words, or inflections of them: {{banned_terms}}
7. Do not mention the title. Describe the idea with synonyms, descriptions or an example instead of
   the passage's own terminology. A reader who has not seen the passage should still know what you mean.
```
The programmatic check rejects the query if any banned token appears. This set exists to isolate the embedding model's semantic ability from keyword matching.

**Prompt `gen_identifier_v1` (type `identifier`)**: the code selects one identifier `{{identifier}}` that occurs in the passage.

```
Write 1 query that naturally contains the exact identifier {{identifier}} (spelled exactly like that),
asking for something the PASSAGE states about it. Do not copy other phrases from the passage.
Same JSON format. The identifier must appear in the query.
```
The code verifies `identifier in query`. This set tests the exact-match (lexical) path.

**Prompt `gen_multi_v1` (type `multi`)**

```
PASSAGE A: """{{a}}"""
PASSAGE B: """{{b}}"""
{{optional PASSAGE C}}

Write 1 query from this agent whose COMPLETE answer needs a fact from EACH passage. Neither passage
alone may be enough. Return: {"queries":[{"query":"...","parts":[{"passage":"A","answer_span":"...","anchors":["..."]},
{"passage":"B","answer_span":"...","anchors":["..."]}]}]}
```

**Prompt `gen_broad_v1` (type `broad`)**: show Title, heading path and passage.

```
Write 1 broad, under-specified request an engineer might type when starting to explore this topic,
for example "what constraints apply to X" or "how does X work here". It should be answerable by
several passages about the topic, not only this one. Same JSON; answer_span is one fact from the PASSAGE.
```

**Prompt `gen_longcr_v1` (type `long_cr`, provisional until you confirm what agents actually send)**

```
Write a change-request style paragraph of 60 to 120 words, as a business stakeholder would write it
for the Digital Withdrawal application, proposing a small change (invent a plausible one) that touches
the subject of the PASSAGE. The agent must consult the existing baseline to assess impact.
Do not copy wording from the passage. Return: {"queries":[{"query":"<the paragraph>",
"impacted_fact":"<one sentence: the baseline fact the agent must look up>","answer_span":"...","anchors":["..."]}]}
```

### 6.5 Stage 5: programmatic filters (no LLM, free, essential)

Apply to every generated query. `gen_queries()` in the appendix implements checks 1–6 (the identifier-present check is its `must_include` argument) and re-prompts the LLM with the exact problem (up to 3 tries). Checks 7–8 are separate passes over the whole set.

1. Valid JSON and expected keys.
2. **Length:** 6–160 words (identifier queries may be shorter).
3. **Verbatim answer span:** `answer_span` must be a substring of the passage after whitespace and case normalisation. This catches fabricated evidence.
4. **Anchors present:** every `anchors` string must occur in the passage.
5. **Overlap filter:** fraction of the query's content tokens that also occur in the passage must be **≤ 0.60** for `single`, **≤ 0.25** for `paraphrase`. Record the value as `overlap`.
6. **Banned-term check** (paraphrase) and **identifier-present check** (identifier).
7. **Near-duplicate removal:** drop a query if its content-token Jaccard similarity with another query for the same agent is > 0.7. If you also have a *second* embedding model available, use cosine > 0.9 on that model, not on `mxbai-embed-large`, to avoid biasing towards your own retriever.
8. **No sensitive content:** reject queries containing e-mail addresses, long digit strings or anything resembling credentials.

Expect to discard 15–30% of raw generations; that is normal.

### 6.6 Stage 6: label expansion by pooled LLM judging

Without this stage only the source passage is labelled, which understates every retriever. For each surviving positive query:

**Step 1, build the candidate pool (section level, agent-permitted passages only).** Take the union of:

- top 20 by **vector only** (your embedder, no bonuses);
- top 20 by **your full pipeline** (`retrieve()` with policy and lexical bonuses);
- top 20 by an **independent lexical ranker** that does not use embeddings (a simple BM25, or token overlap over all permitted passages); this source is deliberately independent of your retriever;
- the **source passage** (and the extra passages for `multi`);
- if you have a second embedding model, its top 20.

Typical pool size: 20–40 passages per query.

**Step 2, judge every (query, passage) pair with J1 and J2.**

**Prompt `judge_v1`:**

```
You are a strict relevance assessor for a retrieval system.

AGENT
{{persona_card}}

QUERY
{{query}}

PASSAGE
Document: {{document_title}}   Section: {{heading_path}}
Text: """{{passage_text}}"""

GRADING SCALE
3 = The passage ALONE answers the query.
2 = The passage contains a necessary part of the answer or a key supporting fact.
1 = Related background that helps but is not needed to answer.
0 = Not useful for this query.

RULES
- Judge only from the passage text. Do not use outside knowledge.
- Sharing a topic or keywords is not enough: if the information asked for is not stated, grade at most 1.
- If you give 2 or 3, quote the exact words that justify it in answer_span.

Return JSON with the keys in THIS order: {"reason":"<one or two sentences>","answer_span":"<exact quote or null>","grade":<0|1|2|3>}
```
Putting `reason` before `grade` makes the model reason first. Code verifies that any non-null `answer_span` is a substring of the passage; if not, set the grade to 0 and flag the case.

**Step 3, combine the two judges.**

| J1 vs J2 | Final grade | Action |
|---|---|---|
| Equal | that grade | none |
| Differ by 1 | the **lower** grade | flag for human review if the case is in `test` |
| Differ by ≥ 2 | undecided | **always** send to human |

**Step 4, build `expected_targets`.** Keep every passage with final grade ≥ 1. Set `label_source` to `source` for the passage the question was written from, otherwise `pooled_judge`. For each target set `must_contain` to the verified anchors of that passage (for pooled passages ask J1 to supply anchors, verify them by code, drop the target's anchors if verification fails).

**Cost control:** judge **passages (sections), not chunks**; use one judge for `dev`, both for `test`. Budget in §12.

### 6.7 Stage 7: negatives, isolation, and multi-passage checks

**Negatives (15 cases).** Goal: questions that *sound* in-domain but the corpus cannot answer, because a weak retriever with no cutoff will return confident-looking junk.

*Generate* with prompt `gen_negative_v1`. Input: persona card plus a **topic map** (the document titles and level-2 headings of the documents this agent may read, built by code, no body text).

```
Write 6 messages this agent might send that sound like normal questions about this application but ask
for a capability, rule, number or component that is NOT part of the application described by the topic map
(a plausible feature that does not exist, a policy that is not defined, an integration that is absent).
They must be near-misses, not obviously off-topic: no weather, no general knowledge.
Return {"queries":[{"query":"...","why_unanswerable":"..."}]}
```

*Verify* with three independent checks; keep only queries passing all three:

1. **Verifier V** receives the **whole permitted corpus** plus the query and returns `{"answerable":"yes|partial|no","passages":[...]}`. Keep only `no`.
2. **Pooled judging** (§6.6) of the top 10 retrieved passages: all must be graded 0 or 1.
3. **Human** confirms 100%.

Keep 3 per agent. Expected behaviour: the system returns nothing above the cutoff.

**Isolation (12 cases: 3 each for SDLC-01, 02, 04, 05).** Goal: confirm that a document an agent may not read can never appear in its results, even when it is the best semantic match.

*Generate* with the persona card of agent X plus a passage P from a document **X is not permitted to read**:

```
Write 2 queries that THIS agent might plausibly send whose best answer is in the PASSAGE.
(Same rules and JSON as gen_single_v1.)
```
*Verify:* Verifier V is given agent X's *permitted* corpus and each query; keep queries where the answer is `partial` or `no` (so the forbidden passage really is the best match). *Label:* `must_not_retrieve = [document_id of P]`; no positive targets; `split = gate`. Assert in the validator that the document is truly not permitted for that agent.

**Multi-passage sufficiency check.** For each `multi` query run Verifier V (or J1) on each passage *alone*: "Can this passage alone fully answer?" Keep the case only if every single passage answers `partial` or `no`. If one passage alone suffices, convert the case to `single`.

---

## 7. Stage 8: human verification (what exactly the person checks)

| Set | Share reviewed | Time per case | Who |
|---|---|---|---|
| `test` positives | **100%** (54) | about 3 min | SME |
| Negatives, isolation | **100%** (27) | about 2 min | SME |
| `dev` positives | random **20%** (about 16) | about 3 min | SME |
| Double-labelled sample (for agreement) | 20% of the reviewed set, by a second person | about 3 min | second reviewer |

Total about 5 hours for one SME. **Checklist per case:**

1. Is the query natural for that agent (not obviously machine-written)? If not, rewrite or drop.
2. Does the labelled **grade-3 passage really answer it alone**? If not, regrade.
3. Look at the top 5 passages by judge score that are *not* in the targets. Any that should be? Add them.
4. For negatives: read the query once more against the topic map. Truly unanswerable?
5. For isolation: is the document really forbidden for that agent, and is the question a fair one?
6. Mark `human_verified: true`, initials and date.

**Agreement check.** On the double-labelled sample compute exact agreement and **Cohen's kappa** between the human and the LLM judges (and between two humans). Target kappa ≥ 0.6. If lower: tighten the rubric wording in `judge_v1`, regenerate judgments for the affected cases, re-check.

Cases a human rejects are removed; **do not replace them by hand-picking easy ones**. Regenerate from the same plan row with a new seed.

---

## 8. Stage 9: dataset file format

One JSON file. Fields not read by today's `eval.py` are ignored by it and used by the validator and the new reporting (see §13).

```json
{
  "dataset_version": "1.0",
  "corpus_version": "<sha256 of rag_ingestion_manifest.yaml>",
  "application_id": "DIGITAL_WITHDRAWAL",
  "rag_scope_id": "digital_withdrawal",
  "default_top_k": 5,
  "generation": {
    "generator": {"provider": "<name>", "model": "<id>", "temperature": 0.8},
    "judges": [{"model": "<id-1>"}, {"model": "<id-2>"}],
    "prompt_versions": ["gen_single_v1", "judge_v1"],
    "created": "<ISO date>"
  },
  "test_cases": [
    {
      "test_id": "EVAL-SDLC04-S-007",
      "agent_id": "SDLC-04",
      "query_type": "single",
      "split": "dev",
      "group_id": "<primary passage_id>",
      "ci_smoke": false,
      "difficulty": "medium",
      "query": "<text>",
      "query_style": "question",
      "overlap": 0.18,
      "expected_targets": [
        {"passage_id": "DW-KB-006::<hash>", "document_id": "DW-KB-006", "heading_path": "<exact>",
         "grade": 3, "must_contain": ["<anchor>"], "label_source": "source"},
        {"passage_id": "DW-KB-007::<hash>", "document_id": "DW-KB-007", "heading_path": "<exact>",
         "grade": 2, "must_contain": ["<anchor>"], "label_source": "pooled_judge"}
      ],
      "must_not_retrieve": [],
      "expect_empty": false,
      "provenance": {"source": "llm", "prompt_version": "gen_single_v1", "human_verified": true, "reviewer": "<initials>"}
    },
    {
      "test_id": "EVAL-SDLC02-N-001", "agent_id": "SDLC-02", "query_type": "negative", "split": "dev",
      "group_id": "NEG::SDLC-02::1", "query": "<near-miss question>",
      "expected_targets": [], "must_not_retrieve": [], "expect_empty": true
    },
    {
      "test_id": "EVAL-SDLC01-I-001", "agent_id": "SDLC-01", "query_type": "isolation", "split": "gate",
      "group_id": "ISO::SDLC-01::1", "query": "<question whose best answer is in a forbidden document>",
      "expected_targets": [], "must_not_retrieve": ["<forbidden document_id>"], "expect_empty": false
    }
  ]
}
```

Rules: `passage_id` is the primary label key; `heading_path` is stored for readability and for today's `eval.py` (it matches by prefix, so a parent heading also matches its children; switch to exact matching when you make the `eval.py` changes in §13). Never use `chunk_id` in labels.

---

## 9. The protocol: which portion of the data is used for what

This is the section to give your team. Read it as a contract.

### 9.1 The splits

| Split | Size | Selected how | Hard rule |
|---|---|---|---|
| `dev` | 81 positives + 9 negatives (+ `ci_smoke` flag on 20 of the positives) | Grouped, document-stratified split (§10) | Free to inspect individual failures and tune on |
| `test` | 54 positives + 6 negatives | Same split | **Frozen.** Never tune on it. Aggregate numbers only until a release decision |
| `gate` | 12 isolation cases | Not split, all of them, every run | Zero tolerance. A single violation fails the build |
| `gold` | 20 human-written | Written by SMEs and from smoke tests R01–R10 | **Never tuned on, never regenerated.** Independent ruler |

### 9.2 What each set is used for, precisely

**`dev` (tuning and diagnosis).** Everything you change on purpose is decided here:

| Decision | Compare on `dev` using |
|---|---|
| Chunk size, overlap, small-section merging | nDCG@5, Recall@5 on `single` and `multi` |
| Contextual header on/off | nDCG@5, MRR on all positives |
| Query-instruction prefix for the embedding model | MRR on `paraphrase` and `single` |
| Candidate pool size, `top_k` default | Recall@K and Precision@K sweep (K = 1, 3, 5, 10) |
| Lexical weight, priority bonus, canonicality bonus | Ablation: vector only / + lexical / + policy; nDCG@5 |
| Adding real BM25 + rank fusion | MRR on `identifier`; no regression on `paraphrase` |
| **`max_cosine_distance` cutoff** | Trade-off curve: Recall@5 on positives against empty-result rate on dev negatives (§9.4) |

Reading individual failed cases is allowed and encouraged **on `dev` only**.

**`ci_smoke` (20 `dev` cases: 4 per agent, covering `single`, `paraphrase`, `identifier`, `multi`).** Runs on **every pull request** (about a minute). It answers only "did this change break retrieval?", not "is it better?". Gate: MRR and nDCG@5 must not drop more than 0.05 below the stored baseline.

**`test` (honest final measurement).** Used exactly for:

1. the **baseline** after you finish tuning on `dev`;
2. each **release candidate** (and nothing else).

Keep a **test ledger** (date, git commit, config hash, who ran it, headline numbers). Rules: do not read individual test failures while you are still tuning; if you do investigate test failures after a release decision, count that as a "look". After about **5 looks** the test set is *burned* (your decisions have started to fit it): generate a fresh test split from passages not yet used as primary sources, or from new real queries (§12).

**`gold` (reality check).** Run at release alongside `test`. Two uses: (a) it is the only set whose truth does not depend on an LLM; (b) comparing gold scores with synthetic scores measures **synthetic inflation** (§10.4). Never tune on it.

**`gate` / isolation (security regression).** Run on every pull request and every release. Pass condition: for every case, **no chunk from any `must_not_retrieve` document appears** in the results for that agent. This test is deterministic, not statistical; report it as pass/fail, not as a score.

**Negatives (calibration and abstention).** The `dev` negatives choose the distance cutoff (§9.4); the `test` negatives report the final **empty-result rate** (the fraction of negative queries for which nothing is returned). An agent that always receives something will tend to answer from weak evidence.

### 9.3 The query types as diagnostic slices (not separate datasets)

Each type is a *slice* of dev/test used to diagnose where a weakness lies. Report metrics per slice. If a slice score is low, here is what it usually means and what to try:

| Slice | Low score suggests | Try first |
|---|---|---|
| `paraphrase` | Embedding model or chunk context is weak at meaning | Query prefix, contextual header, larger/merged chunks, another embedding model |
| `identifier` | Exact tokens are lost in embeddings | Add real BM25 and rank fusion (RRF); keep identifiers in the header |
| `multi` | Evidence is split across chunks; `top_k` too small | Raise pool and `top_k`; merge small sections; parent-section retrieval |
| `broad` | Ranking among many related passages is poor; precision falls | Re-ranker; policy weights; smaller `top_k` |
| `long_cr` | Long text dilutes the query vector | Query rewriting/summarising before embedding; extract key phrases |
| `single` (all weak) | Fundamental retrieval problem | Check ingestion, chunk size, embedding model/dimension, cutoff too tight |

### 9.4 Calibrating the cutoff with dev positives and dev negatives

For each candidate cutoff in {0.35, 0.45, 0.55, 0.65, 0.75} run the dev positives and dev negatives and record (a) mean Recall@5 on positives, (b) empty-result rate on negatives. Choose the **loosest cutoff that still reaches your required empty-result rate on negatives while losing at most 0.02 Recall@5** versus no cutoff. Confirm once on `test`. The 0.65 in `config.py` is currently a guess.

### 9.5 Timeline of use

```
 build dataset ─► tune on dev (many runs) ─► freeze config ─► test baseline (1 run, ledger)
                                                   │
        every PR:  ci_smoke + gate                 │   every release candidate: test + gold + gate
```

---

## 10. Stage 10 and 11: split, validate, sanity-check

### 10.1 Split rules (implemented in `grouped_split()`)

1. **Group before splitting.** All cases sharing a `group_id` (same primary passage, or a paraphrase/variant family) go to the **same** split. Splitting at case level would put the same passage in `dev` and `test` and silently leak.
2. **Stratify by document**, so both splits cover as many of the 13 documents as the data allows. Verified on a simulated 135-case plan against your real corpus: **13 of 13 documents in both splits, zero passages crossing, test share about 0.40 to 0.43, and identical output for a fixed seed.** Because whole passage-groups move together, the exact dev/test counts shift by a few cases from plan to plan; the 81/54 figures in this guide are targets, not guarantees.
3. **Report balance** with `split_report()`: per agent, per type, per document. Fix visible imbalances (for example an agent with fewer than 8 `test` cases) by regenerating, not by moving cases by hand.
4. Negatives, isolation and gold are assigned by their own rules in §9.1.

### 10.2 Validate (stop if non-empty)

`validate_dataset()` checks: `corpus_version` equals the current manifest hash; unique `test_id`; known agent; known `query_type`; valid `split`; every target's `passage_id` exists; **the agent is permitted to read the target's document** (otherwise the label is unreachable by construction); every `must_contain` anchor occurs in the passage text; grade in 1–3; negatives have no targets and `expect_empty`; isolation cases name a document that is truly forbidden for that agent. It was tested against deliberately broken cases and caught each.

### 10.3 Sanity runs that test the *dataset* before you trust it

| Run | Expected | If not |
|---|---|---|
| **Oracle**: feed each case's own labelled passages in as "retrieved" | All four metrics = 1.0 | Bug in labels or in `eval.py` matching |
| **Random baseline**: random permitted passages | Scores near chance, far below your system | Labels too broad; too many grade-1 targets |
| **Lexical-only baseline** (token overlap, no embeddings) | High on `identifier`; clearly lower than your system on `paraphrase` | If lexical-only is very high on `paraphrase`, those questions are leaky: tighten the banned-term/overlap filters and regenerate |
| **Source-only labels vs pooled labels** | Pooled labels raise Recall of strong systems modestly | If identical, pooling did nothing: check the candidate pool |

### 10.4 Measure synthetic inflation with `gold`

Run the same system on `test` positives and on `gold`. Compute the gap in MRR and nDCG@5. If the synthetic score exceeds the gold score by **more than about 0.15**, the synthetic set is too easy: lower the overlap thresholds, add more `paraphrase` and `broad` cases, rewrite the weakest prompts, regenerate `dev` and `test`. Report the gap with every release.

### 10.5 Statistics

With about 54 test positives and a per-case standard deviation of roughly 0.3–0.4, the standard error of a mean metric is about **0.05**. Therefore:

- Do not trust differences smaller than about 0.08–0.10 between two configurations measured independently.
- Compare configurations on the **same cases** (paired differences); this is much tighter.
- Report a confidence interval using a **group bootstrap**: resample `group_id`s, not cases (`bootstrap_ci()` in the appendix), because cases from one passage are not independent.
- Per-slice numbers on `test` (4 to 8 cases each) are indicative only; diagnose slices on `dev`.

---

## 11. Maintenance

| Event | Action |
|---|---|
| A document is edited | Recompute `corpus_version`; re-run inventory; labels pointing to changed passages are invalid; regenerate those cases; keep unchanged ones |
| A document is replaced (CR1: `DW-KB-007` → `DW-KB-007-V2`) | Because labels use `passage_id` (document + heading), re-map labels for the replaced document by heading; regenerate any whose heading disappeared. Prefer keeping `document_id` stable and bumping only `version` |
| Chunker, embedding model, scoring weights, or corpus change | Re-run `dev` and `test`; record in the ledger |
| Test set looked at about 5 times | Refresh the test split (§9.2) |
| Real agent queries become available | Sample 100+, label with the same pipeline from §6.6 onward, human-verify, add as a new `real` split; it outranks synthetic in decisions |

---

## 12. Effort and cost (estimates; check your provider's price sheet)

| Item | Volume | Tokens (rough) |
|---|---|---|
| Generation (plan rows plus retries) | about 190 calls × about 1,500 | about 0.3 M |
| Negatives and isolation generation | about 15 calls | negligible |
| Corpus verifier (negatives 15 + isolation 12 + multi 20, whole permitted corpus about 15–20k tokens each) | about 47 calls | about 0.8–1 M |
| **Pooled judging** (about 25 unique passages × 2 judges × about 700 tokens, per positive/negative query) | about 150 queries | **about 5–6 M (dominant)** |
| **Total** | | **about 6–8 M tokens** |

Reduce cost by judging sections not chunks, using one judge on `dev`, and capping the pool at 25 passages. Human time: about 5 h review plus 1 h to write 10 gold cases.

Suggested schedule: day 1 governance, inventory, plan, prompts; day 2 generation and filters; day 3 pooling and judging; day 4 human review; day 5 split, validate, sanity runs, baseline.

---

## 13. What `eval.py` must support before this dataset is usable

(The detailed reasons are in the review report, CR3-06 to CR3-14.) Minimum changes:

1. Section-level matching used identically by all four metrics (prefer exact `heading_path` match).
2. Best-unmatched target assignment.
3. `recall_min_grade` (compute Recall over grades ≥ 2; nDCG over all grades).
4. Support `expect_empty` (score = 1 if nothing returned, else 0 → report as empty-result rate) and `must_not_retrieve` (hard pass/fail gate).
5. Dataset validation at load time (the validator in the appendix).
6. Run by `--split dev|test|gold|gate|ci_smoke`; report per agent, per `query_type`, and K = 1, 3, 5, 10.
7. Group-bootstrap confidence intervals; a baseline file and a non-zero exit code on regression.
8. Restrict `/v1/rag/eval` to allow-listed dataset names and admin authentication.

---

## 14. Assumptions to revisit when you answer the open questions

| Open question from the review | Assumption made here | What changes if wrong |
|---|---|---|
| Q5: what agents actually send | Mix of short questions, keywords and 2 long CR-style queries per agent | Re-weight `long_cr` and styles |
| Q7: is `consumer_agents` a compliance boundary | Yes, isolation is a zero-tolerance gate | If only relevance, isolation becomes a normal slice |
| Q2: what a "module" is | Label unit is the passage (document + heading), independent of partitions | Labels need no change; partition design is separate |
| Q8: labelling capacity | One SME about 6 h, one second reviewer for 20% | Less time: review `test` 100% and cut dev review to 10% |

---

## Appendix A: Tested helper code

All functions below were executed against your real corpus. Results: inventory built 208 passages; the split test produced 13 of 13 documents in both splits with zero leakage and deterministic output; the validator caught each deliberately broken case; `gen_queries()` survived a stub provider that returned invalid JSON, a query copying the passage, a fabricated answer span, and a code-fenced reply, then kept the one good query; `bootstrap_ci()` ran on grouped data. The LLM call itself is left to you (`call_llm(system, user) -> str`), so it works with any provider.

```python
"""Deterministic (non-LLM) helpers for building the synthetic RAG eval dataset."""
from __future__ import annotations
import collections, hashlib, json, random, re
from pathlib import Path
import yaml
from rag.chunking import chunks            # reuse YOUR chunker so heading_path strings match retrieval exactly

_TOK = re.compile(r"[a-z0-9_]{2,}")
_STOP = set("the a an and or of to in on for is are be by with as at from that this it its how what which when why do does can should not".split())

def toks(s):            # content tokens (stop words removed)
    return {t for t in _TOK.findall(s.lower()) if t not in _STOP}

def passage_id(doc_id, heading_path):
    return f"{doc_id}::{hashlib.sha1(heading_path.encode()).hexdigest()[:8]}"

def build_inventory(pack_dir, chunk_size=900, overlap=140):
    pack = Path(pack_dir)
    manifest = yaml.safe_load((pack/"manifests/rag_ingestion_manifest.yaml").read_text(encoding="utf-8-sig"))
    inv = []
    for d in manifest["documents"]:
        if not d.get("enabled", True): continue
        text = (pack/d["file"]).read_text(encoding="utf-8-sig")
        by = collections.OrderedDict()
        for heading, body in chunks(text, chunk_size, overlap):
            by.setdefault(heading, []).append(body)
        for i, (heading, bodies) in enumerate(by.items()):
            body = "\n".join(bodies)
            inv.append(dict(passage_id=passage_id(d["document_id"], heading), document_id=d["document_id"],
                            heading_path=heading, order=i, text=body, n_chars=len(body),
                            consumer_agents=d["consumer_agents"], canonicality=d["canonicality"],
                            knowledge_category=d["knowledge_category"]))
    manifest_sha = hashlib.sha256((pack/"manifests/rag_ingestion_manifest.yaml").read_bytes()).hexdigest()
    return inv, manifest_sha

def eligible(inv, agent, min_chars=250, permitted=True):
    return [p for p in inv if ((agent in p["consumer_agents"]) == permitted) and p["n_chars"] >= min_chars]

def query_overlap(query, passage_text):
    q = toks(query)
    return len(q & toks(passage_text)) / len(q) if q else 0.0

def anchors_ok(anchors, passage_text):
    low = passage_text.lower()
    return all(a.lower() in low for a in anchors)

def grouped_split(cases, test_frac=0.4, seed=13):
    """Leak-free split. (1) All cases sharing a group_id (same primary passage, or a paraphrase family)
    go to the same split. (2) Groups are balanced per primary DOCUMENT so both dev and test cover as many
    documents as the data allows. group_id must look like '<document_id>::<hash>' (a passage_id)."""
    groups = collections.defaultdict(list)
    for c in cases: groups[c["group_id"]].append(c)
    by_doc = collections.defaultdict(list)
    for g in groups: by_doc[g.split("::")[0]].append(g)
    rng = random.Random(seed); have = {"test": 0, "dev": 0}
    for doc in sorted(by_doc):
        keys = sorted(by_doc[doc]); rng.shuffle(keys)
        n_doc = sum(len(groups[k]) for k in keys); tgt = {"test": test_frac*n_doc, "dev": (1-test_frac)*n_doc}; got = {"test": 0, "dev": 0}
        for i, k in enumerate(keys):
            if i == 0:   # first group of a doc goes to the split that is globally behind, so tiny docs spread evenly
                s_ = "test" if have["test"] < test_frac*(have["test"]+have["dev"]+1) else "dev"
            else:
                s_ = max(tgt, key=lambda x: tgt[x]-got[x])
            for c in groups[k]: c["split"] = s_
            got[s_] += len(groups[k]); have[s_] += len(groups[k])
    return cases

def split_report(cases):
    out = collections.defaultdict(collections.Counter)
    for c in cases:
        out["by_split"][c["split"]] += 1
        out["by_agent_split"][(c["agent_id"], c["split"])] += 1
        out["by_type_split"][(c["query_type"], c["split"])] += 1
    docs = collections.defaultdict(set)
    for c in cases:
        for t in c.get("expected_targets", []): docs[t["passage_id"].split("::")[0]].add(c["split"])
    out["docs_in_both"] = [d for d, v in docs.items() if len(v) == 2]; out["docs_total"] = len(docs)
    return out

def validate_dataset(ds, inv, manifest_sha, agents_allowed):
    errs = []; by_pid = {p["passage_id"]: p for p in inv}; seen = set()
    if ds.get("corpus_version") != manifest_sha: errs.append("corpus_version != current manifest sha256")
    for c in ds["test_cases"]:
        t = c["test_id"]
        if t in seen: errs.append(f"{t}: duplicate test_id")
        seen.add(t)
        if c["agent_id"] not in agents_allowed: errs.append(f"{t}: unknown agent {c['agent_id']}")
        if c["query_type"] not in {"single","paraphrase","identifier","multi","broad","long_cr","negative","isolation"}:
            errs.append(f"{t}: bad query_type")
        if c.get("split") not in {"dev","test","gold","gate"}: errs.append(f"{t}: bad split")
        if c["query_type"] == "negative":
            if c["expected_targets"] or not c.get("expect_empty"): errs.append(f"{t}: negative must have no targets and expect_empty=true")
        elif c["query_type"] == "isolation":
            if not c.get("must_not_retrieve"): errs.append(f"{t}: isolation needs must_not_retrieve")
        elif not c["expected_targets"]: errs.append(f"{t}: no expected_targets")
        for tg in c.get("expected_targets", []):
            p = by_pid.get(tg.get("passage_id"))
            if not p: errs.append(f"{t}: target passage not in inventory"); continue
            if c["agent_id"] not in p["consumer_agents"]: errs.append(f"{t}: agent not permitted to read {p['document_id']} (unreachable label)")
            if not anchors_ok(tg.get("must_contain", []), p["text"]): errs.append(f"{t}: must_contain anchor not found in passage")
            if tg.get("grade") not in (1,2,3): errs.append(f"{t}: grade must be 1..3")
        for d in c.get("must_not_retrieve", []):
            if not any(p["document_id"] == d and c["agent_id"] not in p["consumer_agents"] for p in inv):
                errs.append(f"{t}: must_not_retrieve {d} is actually permitted for the agent (not an isolation case)")
    return errs


# ---------------------------------------------------------------- generation helpers (provider-agnostic)
def norm_ws(s): return re.sub(r"\s+", " ", s).strip().lower()
def span_in_passage(span, text): return bool(span) and norm_ws(span) in norm_ws(text)

def banned_terms(passage, n=12):
    """Most frequent content tokens of the passage + heading words: the paraphrase generator may NOT use these."""
    cnt = collections.Counter(t for t in _TOK.findall(passage["text"].lower()) if t not in _STOP and len(t) > 3)
    heading = toks(passage["heading_path"])
    return sorted(heading | {t for t, _ in cnt.most_common(n)})

def parse_json(raw):
    fence = "`" * 3                       # built at runtime so this file can sit inside a markdown code block
    raw = re.sub(rf"^{fence}(?:json)?|{fence}$", "", raw.strip(), flags=re.M).strip()
    return json.loads(raw)

def gen_queries(passage, call_llm, build_prompt, *, query_type="single", max_overlap=0.60, max_tries=3, banned=None, must_include=None):
    """Ask the LLM for queries about ONE passage; keep only those that pass every programmatic check.
    call_llm(system, user) -> raw text. build_prompt(passage, feedback) -> (system, user)."""
    feedback = ""
    for attempt in range(max_tries):
        system, user = build_prompt(passage, feedback)
        try: items = parse_json(call_llm(system, user))["queries"]
        except Exception as e: feedback = f"Your last output was not valid JSON ({e}). Return ONLY the JSON object."; continue
        kept, problems = [], []
        for it in items:
            q = (it.get("query") or "").strip()
            if not (6 <= len(q.split()) <= 160 or query_type == "identifier"): problems.append(f"bad length: {q[:40]}"); continue
            if not span_in_passage(it.get("answer_span", ""), passage["text"]): problems.append("answer_span is not a verbatim substring of the passage"); continue
            if not anchors_ok(it.get("anchors", []), passage["text"]): problems.append("an anchor is not in the passage"); continue
            ov = query_overlap(q, passage["text"])
            if ov > max_overlap: problems.append(f"query copies the passage (overlap {ov:.2f} > {max_overlap})"); continue
            if banned and any(b in toks(q) for b in banned): problems.append("query used a banned term"); continue
            if must_include and must_include not in q: problems.append(f"query must contain the exact identifier {must_include}"); continue
            kept.append(dict(query=q, style=it.get("style", "question"), answer_span=it["answer_span"], anchors=it.get("anchors", []), overlap=round(ov, 3)))
        if kept: return kept
        feedback = "Fix these problems and try again: " + "; ".join(problems[:5])
    return []

def bootstrap_ci(per_group_scores, n_boot=2000, seed=7, alpha=0.05):
    """per_group_scores: {group_id: [metric values of cases in that group]}.  Resamples GROUPS (not cases)
    because cases from the same passage are not independent. Returns (mean, lo, hi)."""
    rng = random.Random(seed); keys = list(per_group_scores)
    def mean_of(ks):
        vals = [v for k in ks for v in per_group_scores[k]]; return sum(vals) / len(vals)
    boots = sorted(mean_of([rng.choice(keys) for _ in keys]) for _ in range(n_boot))
    return mean_of(keys), boots[int(alpha / 2 * n_boot)], boots[int((1 - alpha / 2) * n_boot) - 1]
```

### How the pieces connect (driver sketch)

```python
inv, sha = build_inventory("applications/digital_withdrawal/rag_ingestion_pack")   # stage 1
# stage 2: persona cards from agent_retrieval_matrix.csv  (one dict per agent)
# stage 3: sample plan rows with random.Random(13), respecting quotas and the 3-per-passage cap
for row in plan:
    passage = by_id[row["primary_passage_id"]]
    banned  = banned_terms(passage) if row["query_type"] == "paraphrase" else None
    kept    = gen_queries(passage, call_llm, my_prompt_builder_for(row, persona), query_type=row["query_type"],
                          max_overlap=0.25 if row["query_type"] == "paraphrase" else 0.60, banned=banned)   # stages 4-5
    # stage 6: pool candidates, judge with J1/J2, build expected_targets
    # stage 7: negatives/isolation via their own prompts + verifier V
# stage 8: human review export (CSV of query, targets, judge reasons) -> import corrections
# stages 9-11:
grouped_split(cases, test_frac=0.4, seed=13)
errors = validate_dataset(dataset, inv, sha, {"SDLC-01","SDLC-02","SDLC-03","SDLC-04","SDLC-05"})
assert not errors, errors
```

---

## Appendix B: Final checklist

- [ ] Data-sharing policy for the provider confirmed; only synthetic/masked documents sent
- [ ] `corpus_version` recorded; repository tagged
- [ ] Passage inventory built; `(root)` and < 150-character passages excluded
- [ ] Persona cards generated from the matrix
- [ ] Sampling plan written and reproducible (seed 13); every document ≥ 6 primary cases; ≤ 3 cases per passage
- [ ] Generator and at least one judge are different model families
- [ ] All prompts versioned in Git; every LLM call in `llm_ledger.jsonl`
- [ ] All filters in §6.5 applied; discard rate recorded
- [ ] Pooled candidates include an embedding-independent source
- [ ] Judges disagree by ≥ 2 → human; kappa ≥ 0.6 on the double-labelled sample
- [ ] Negatives: verifier + pooled judge + human all agree "unanswerable"
- [ ] Isolation: forbidden documents verified; validator confirms
- [ ] 100% of `test`, negatives, isolation human-verified
- [ ] Grouped, document-stratified split; `split_report()` reviewed
- [ ] `validate_dataset()` returns no errors
- [ ] Oracle = 1.0; random baseline low; lexical-only baseline sane on `paraphrase`
- [ ] Gold written (10 smoke tests + 10 SME), never tuned on
- [ ] Gold-vs-synthetic gap measured (< about 0.15)
- [ ] `eval.py` changes in §13 done; `ci_smoke` and `gate` wired into CI
- [ ] Test ledger started; refresh rule agreed (about 5 looks)
