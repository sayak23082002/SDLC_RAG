"""Tests for the Knowledge Hub (rag/knowledge.py). No network, no Chroma: FakeStore + DeterministicEmbedder."""
from __future__ import annotations

import unittest

from rag.config import Settings
from rag.errors import KnowledgeBackendError, KnowledgeNotFoundError, KnowledgeValidationError
from rag.knowledge import (
    KnowledgeHubService, bm25_scores, chunk_section, parse_sections, query_terms, slugify,
)
from tests.fakes import DeterministicEmbedder, FakeStore

APP = "demo_app"
ALL = ["SDLC-01", "SDLC-02", "SDLC-03", "SDLC-04", "SDLC-05"]

SDD = """# Enterprise SDD

Intro paragraph about the system.

<!-- section_id: persistence -->
## Persistence

The ledger uses PostgreSQL with WAL archiving. Table LEDGER_ENTRY holds postings.

<!-- section_id: security -->
## Security

All APIs require OAuth2. Error code ERR-4031 means token expired.

## Deployment

Containers run on Kubernetes.

```bash
# this is a comment, not a heading
kubectl apply -f deploy.yaml
```
"""


def make(settings: Settings | None = None, store=None) -> KnowledgeHubService:
    return KnowledgeHubService(store or FakeStore(), DeterministicEmbedder(), settings or Settings())


def ingest(svc, doc_id="SDD", text=SDD, **kw):
    kw.setdefault("allowed_agents", ALL)
    kw.setdefault("title", doc_id)
    return svc.ingest(APP, doc_id, text, **kw)


class ParseSectionsTests(unittest.TestCase):
    def test_round_trip_invariant(self):
        sections = parse_sections(SDD)
        self.assertEqual("".join(s.text for s in sections), SDD)

    def test_ids_marker_slug_and_preamble(self):
        ids = [s.section_id for s in parse_sections(SDD)]
        self.assertEqual(ids, ["enterprise-sdd", "persistence", "security", "deployment"])

    def test_marker_heading_belongs_to_marker_section(self):
        by_id = {s.section_id: s for s in parse_sections(SDD)}
        self.assertEqual(by_id["persistence"].heading_path, "Enterprise SDD > Persistence")
        self.assertTrue(by_id["persistence"].explicit)
        self.assertEqual(by_id["persistence"].level, 2)

    def test_code_fence_hash_is_not_a_heading(self):
        ids = [s.section_id for s in parse_sections(SDD)]
        self.assertNotIn("this-is-a-comment-not-a-heading", ids)

    def test_preamble_and_duplicate_headings(self):
        text = "Before any heading.\n\n# Same\nA\n# Same\nB\n"
        sections = parse_sections(text)
        self.assertEqual([s.section_id for s in sections], ["_preamble", "same", "same-2"])
        self.assertEqual("".join(s.text for s in sections), text)

    def test_empty_markdown_rejected(self):
        with self.assertRaises(KnowledgeValidationError):
            parse_sections("   \n\n")

    def test_marker_comments_removed_from_chunks(self):
        section = parse_sections("<!-- section_id: a -->\n## A\nbody text here\n")[0]
        chunks = chunk_section(section, 900, 100)
        self.assertTrue(chunks)
        self.assertFalse(any("section_id" in c for c in chunks))

    def test_slugify(self):
        self.assertEqual(slugify("1. Solution Architecture!"), "1-solution-architecture")
        self.assertEqual(slugify("!!!"), "section")


class LexicalTests(unittest.TestCase):
    def test_query_terms_split_identifiers_and_words(self):
        ids, words = query_terms("What does ERR-4031 mean for the ledger_entry table in OAuth2?")
        self.assertIn("ERR-4031", ids)
        self.assertIn("ledger_entry", ids)
        self.assertIn("OAuth2", ids)
        self.assertIn("table", words)
        self.assertNotIn("the", words)

    def test_bm25_prefers_exact_identifier(self):
        scores = bm25_scores(["ERR-4031"], [], ["nothing here", "Error code ERR-4031 means expired"])
        self.assertEqual(scores[0], 0.0)
        self.assertEqual(scores[1], 1.0)


class IngestTests(unittest.TestCase):
    def test_created_unchanged_updated(self):
        svc = make()
        first = ingest(svc)
        self.assertEqual(first["status"], "created")
        self.assertGreater(first["chunks"], 0)
        self.assertEqual(first["sections"], 4)
        again = ingest(svc)
        self.assertEqual(again["status"], "unchanged")
        self.assertEqual(again["chunks"], first["chunks"])
        changed = ingest(svc, text=SDD + "\n## Extra\nNew section.\n")
        self.assertEqual(changed["status"], "updated")
        self.assertEqual(changed["sections"], 5)

    def test_return_chunks_for_audit(self):
        svc = make()
        out = ingest(svc, return_chunks=True)
        self.assertEqual(len(out["chunk_records"]), out["chunks"])
        self.assertEqual(out["chunk_records"][0]["chunk_index"], 0)
        self.assertNotIn("chunk_records", ingest(svc, "OTHER", "# O\ntext\n"))
        self.assertEqual(ingest(svc, return_chunks=True)["chunk_records"], [])  # unchanged => nothing new

    def test_changed_acl_triggers_reingest(self):
        svc = make()
        ingest(svc, allowed_agents=["SDLC-01"])
        self.assertEqual(ingest(svc, allowed_agents=["SDLC-01", "SDLC-02"])["status"], "updated")

    def test_stale_chunks_removed_on_shrink(self):
        svc = make(settings=Settings(chunk_size=900))
        big = "# Doc\n" + "\n".join(f"line {i} " + "x" * 60 for i in range(80))
        a = ingest(svc, "BIG", big)
        b = ingest(svc, "BIG", "# Doc\nshort\n")
        self.assertGreater(a["chunks"], b["chunks"])
        self.assertEqual(b["replaced_chunks"], a["chunks"] - b["chunks"])
        col = svc._chunks(APP)
        self.assertEqual(len(col.get(where={"doc_id": "BIG"}, include=[])["ids"]), b["chunks"])

    def test_validation(self):
        svc = make()
        with self.assertRaises(KnowledgeValidationError):
            ingest(svc, allowed_agents=[])
        with self.assertRaises(KnowledgeValidationError):
            ingest(svc, scope="run")                      # run_id missing
        with self.assertRaises(KnowledgeValidationError):
            ingest(svc, "bad id with spaces")
        with self.assertRaises(KnowledgeValidationError):
            ingest(svc, text="   ")
        with self.assertRaises(KnowledgeValidationError):
            svc.ingest("bad app!", "D", SDD, allowed_agents=ALL)


class VersioningTests(unittest.TestCase):
    def test_old_version_hidden_by_default_and_searchable_with_filters(self):
        svc = make()
        ingest(svc, "ARCH", "# Arch\nVersion one uses monolith.\n", version="v1")
        ingest(svc, "ARCH", "# Arch\nVersion two uses microservices.\n", version="v2")
        docs = svc.list_docs(APP, "SDLC-03")["documents"]
        self.assertEqual([(d["version"], d["status"]) for d in docs], [("v2", "current")])
        docs_all = svc.list_docs(APP, "SDLC-03", include_old=True)["documents"]
        self.assertEqual({(d["version"], d["status"]) for d in docs_all}, {("v1", "old"), ("v2", "current")})
        res = svc.search(APP, "SDLC-03", "monolith", include_old=True)
        self.assertTrue(any(c["version"] == "v1" and c["status"] == "old" for c in res["chunks"]))
        res_v1 = svc.search(APP, "SDLC-03", "monolith", version="v1")
        self.assertTrue(res_v1["chunks"])
        self.assertTrue(all(c["version"] == "v1" for c in res_v1["chunks"]))
        res_cur = svc.search(APP, "SDLC-03", "monolith")
        self.assertTrue(all(c["version"] == "v2" for c in res_cur["chunks"]))

    def test_mark_previous_old_can_be_disabled(self):
        svc = make()
        ingest(svc, "ARCH", "# A\none\n", version="v1")
        ingest(svc, "ARCH", "# A\ntwo\n", version="v2", mark_previous_old=False)
        statuses = {d["version"]: d["status"] for d in svc.list_docs(APP, "SDLC-01", include_old=True)["documents"]}
        self.assertEqual(statuses, {"v1": "current", "v2": "current"})


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.svc = make()
        ingest(self.svc)

    def test_returns_citation_and_section_id(self):
        res = self.svc.search(APP, "SDLC-04", "PostgreSQL WAL archiving ledger postings")
        self.assertGreater(res["count"], 0)
        top = res["chunks"][0]
        self.assertEqual(top["doc_id"], "SDD")
        self.assertEqual(top["section_id"], "persistence")
        self.assertEqual(top["citation"], "[SDD#persistence]")
        self.assertIn("Persistence", top["heading_path"])

    def test_exact_identifier_found_even_when_dense_cutoff_drops_everything(self):
        svc = make(Settings(max_cosine_distance=0.0001))
        ingest(svc)
        res = svc.search(APP, "SDLC-02", "ERR-4031")
        self.assertEqual(res["chunks"][0]["section_id"], "security")
        self.assertTrue(res["chunks"][0]["exact_match"])
        self.assertIsNone(res["chunks"][0]["distance"])

    def test_agent_allow_list_is_hard(self):
        svc = make()
        ingest(svc, "A4ONLY", "# Secret\nbackend only ERR-9999\n", allowed_agents=["SDLC-04"])
        self.assertTrue(svc.search(APP, "SDLC-04", "ERR-9999")["chunks"])
        self.assertEqual(svc.search(APP, "SDLC-02", "ERR-9999")["chunks"], [])
        self.assertEqual(svc.list_docs(APP, "SDLC-02")["documents"], [])
        with self.assertRaises(KnowledgeNotFoundError):
            svc.get_section(APP, "SDLC-02", "A4ONLY", "secret")

    def test_doc_type_and_doc_ids_filters(self):
        ingest(self.svc, "POL-1", "# Policy\nPasswords rotate every 90 days.\n", doc_type="policy")
        res = self.svc.search(APP, "SDLC-01", "passwords rotate", doc_type="policy")
        self.assertEqual({c["doc_id"] for c in res["chunks"]}, {"POL-1"})
        res = self.svc.search(APP, "SDLC-01", "ledger", doc_ids=["SDD"])
        self.assertEqual({c["doc_id"] for c in res["chunks"]}, {"SDD"})

    def test_validation(self):
        with self.assertRaises(KnowledgeValidationError):
            self.svc.search(APP, "SDLC-01", "  ")
        with self.assertRaises(KnowledgeValidationError):
            self.svc.search(APP, "SDLC-01", "x", top_k=0)
        with self.assertRaises(KnowledgeValidationError):
            self.svc.search(APP, "SDLC-01", "x", scope="everything")
        with self.assertRaises(KnowledgeValidationError):
            self.svc.search(APP, "SDLC-01", "x", scope="run")  # run_id missing

    def test_top_k_limits_and_scores_sorted(self):
        res = self.svc.search(APP, "SDLC-01", "ledger kubernetes oauth2 postgresql", top_k=2)
        self.assertLessEqual(res["count"], 2)
        scores = [c["score"] for c in res["chunks"]]
        self.assertEqual(scores, sorted(scores, reverse=True))


class RunIsolationTests(unittest.TestCase):
    def setUp(self):
        self.svc = make()
        ingest(self.svc, "GLOBAL-DOC", "# Global\nShared policy text zebra.\n")
        ingest(self.svc, "CRD", "# CRD\nRun A wants widget alpha.\n", scope="run", run_id="run-A")
        ingest(self.svc, "CRD", "# CRD\nRun B wants widget beta.\n", scope="run", run_id="run-B")

    def ids(self, res):
        return {(c["doc_id"], c["run_id"]) for c in res["chunks"]}

    def test_run_sees_global_and_only_its_own_run_docs(self):
        res = self.svc.search(APP, "SDLC-02", "widget zebra", run_id="run-A")
        self.assertEqual(self.ids(res), {("GLOBAL-DOC", ""), ("CRD", "run-A")})
        res = self.svc.search(APP, "SDLC-02", "widget zebra", run_id="run-B")
        self.assertEqual(self.ids(res), {("GLOBAL-DOC", ""), ("CRD", "run-B")})

    def test_no_run_id_never_leaks_run_data(self):
        res = self.svc.search(APP, "SDLC-02", "widget alpha beta")
        self.assertTrue(all(c["scope"] == "global" for c in res["chunks"]))
        docs = self.svc.list_docs(APP, "SDLC-02")["documents"]
        self.assertEqual([d["doc_id"] for d in docs], ["GLOBAL-DOC"])

    def test_identical_names_do_not_collide(self):
        a = self.svc.get_section(APP, "SDLC-02", "CRD", "crd", run_id="run-A")
        b = self.svc.get_section(APP, "SDLC-02", "CRD", "crd", run_id="run-B")
        self.assertIn("alpha", a["text"])
        self.assertIn("beta", b["text"])
        with self.assertRaises(KnowledgeNotFoundError):
            self.svc.get_section(APP, "SDLC-02", "CRD", "crd", run_id="run-C")

    def test_scope_filter(self):
        res = self.svc.search(APP, "SDLC-02", "widget zebra", run_id="run-A", scope="run")
        self.assertEqual({c["scope"] for c in res["chunks"]}, {"run"})
        res = self.svc.search(APP, "SDLC-02", "widget zebra", run_id="run-A", scope="global")
        self.assertEqual({c["scope"] for c in res["chunks"]}, {"global"})

    def test_delete_run_removes_only_that_run(self):
        out = self.svc.delete_run(APP, "run-A")
        self.assertGreater(out["deleted_chunks"], 0)
        self.assertEqual(self.svc.search(APP, "SDLC-02", "alpha", run_id="run-A", scope="run")["chunks"], [])
        self.assertTrue(self.svc.search(APP, "SDLC-02", "beta", run_id="run-B", scope="run")["chunks"])
        self.assertTrue(self.svc.search(APP, "SDLC-02", "zebra", run_id="run-B")["chunks"])

    def test_applications_are_isolated(self):
        self.svc.ingest("other_app", "X", "# X\nzebra elsewhere\n", allowed_agents=ALL)
        res = self.svc.search(APP, "SDLC-01", "elsewhere")
        self.assertTrue(all(c["doc_id"] != "X" for c in res["chunks"]))


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.svc = make()
        ingest(self.svc)

    def test_outline(self):
        out = self.svc.outline(APP, "SDLC-01", "SDD")
        self.assertEqual([s["section_id"] for s in out["sections"]],
                         ["enterprise-sdd", "persistence", "security", "deployment"])
        self.assertEqual(out["sections"][1]["citation"], "[SDD#persistence]")

    def test_get_section_returns_full_text(self):
        sec = self.svc.get_section(APP, "SDLC-01", "SDD", "security")
        self.assertIn("ERR-4031", sec["text"])
        self.assertEqual(sec["citation"], "[SDD#security]")

    def test_missing_doc_and_section(self):
        with self.assertRaises(KnowledgeNotFoundError):
            self.svc.outline(APP, "SDLC-01", "NOPE")
        with self.assertRaises(KnowledgeNotFoundError):
            self.svc.get_section(APP, "SDLC-01", "SDD", "nope")

    def test_list_docs_paging(self):
        for i in range(3):
            ingest(self.svc, f"D{i}", f"# D{i}\ntext {i}\n")
        page = self.svc.list_docs(APP, "SDLC-01", limit=2, offset=1)
        self.assertEqual(page["total"], 4)
        self.assertEqual(len(page["documents"]), 2)

    def test_delete_document(self):
        out = self.svc.delete_document(APP, "SDD")
        self.assertGreater(out["deleted_chunks"], 0)
        with self.assertRaises(KnowledgeNotFoundError):
            self.svc.delete_document(APP, "SDD")


class RebuildTests(unittest.TestCase):
    def test_rebuild_is_deterministic_and_needs_confirmation(self):
        svc = make()
        ingest(svc)
        ingest(svc, "CRD", "# CRD\nthing\n", scope="run", run_id="r1", allowed_agents=["SDLC-01"])
        col = svc._chunks(APP)
        before = {i: m["checksum"] for i, m in zip(*[col.get(include=["metadatas"])[k] for k in ("ids", "metadatas")])}
        with self.assertRaises(KnowledgeValidationError):
            svc.rebuild(APP, "wrong")
        out = svc.rebuild(APP, APP)
        self.assertEqual(out["documents"], 2)
        after = {i: m["checksum"] for i, m in zip(*[col.get(include=["metadatas"])[k] for k in ("ids", "metadatas")])}
        self.assertEqual(before, after)

    def test_rebuild_recovers_a_wiped_chunk_collection(self):
        svc = make()
        ingest(svc)
        chunks_col = svc._chunks(APP)
        for cid in list(chunks_col.rows):
            chunks_col.rows.pop(cid)
        self.assertEqual(svc.search(APP, "SDLC-01", "ledger")["chunks"], [])
        svc.rebuild(APP, APP)
        self.assertTrue(svc.search(APP, "SDLC-01", "PostgreSQL ledger")["chunks"])


class FailingCollection:
    def __init__(self, inner, fail_on):
        self._inner, self._fail_on = inner, fail_on

    def __getattr__(self, name):
        if name in self._fail_on:
            def boom(*a, **k):
                raise ConnectionError("chroma is down")
            return boom
        return getattr(self._inner, name)


class FailingStore(FakeStore):
    def __init__(self, fail_on):
        super().__init__()
        self.fail_on = fail_on

    def collection(self, name, create=True, metadata=None):
        return FailingCollection(super().collection(name, create, metadata), self.fail_on)


class FailingEmbedder(DeterministicEmbedder):
    def embed(self, texts):
        raise TimeoutError("ollama timeout")


class CPBehaviourTests(unittest.TestCase):
    def test_chroma_query_failure_raises_not_empty(self):
        store = FailingStore({"query"})
        svc = make(store=store)
        with self.assertRaises(KnowledgeBackendError):
            svc.search(APP, "SDLC-01", "anything")

    def test_chroma_get_failure_raises(self):
        with self.assertRaises(KnowledgeBackendError):
            make(store=FailingStore({"get"})).list_docs(APP, "SDLC-01")

    def test_embedding_failure_raises_on_ingest_and_search(self):
        svc = KnowledgeHubService(FakeStore(), FailingEmbedder(), Settings())
        with self.assertRaises(KnowledgeBackendError):
            svc.ingest(APP, "D", "# D\ntext\n", allowed_agents=ALL)
        with self.assertRaises(KnowledgeBackendError):
            svc.search(APP, "SDLC-01", "x")

    def test_failed_ingest_never_marks_doc_committed(self):
        store = FailingStore({"upsert"})
        svc = make(store=store)
        with self.assertRaises(KnowledgeBackendError):
            ingest(svc)
        # nothing listed: the doc row is the commit marker and was never written
        ok = KnowledgeHubService(store, DeterministicEmbedder(), Settings())
        store.fail_on = set()
        self.assertEqual(ok.list_docs(APP, "SDLC-01")["documents"], [])

    def test_health_ok_and_failure(self):
        self.assertEqual(make().health()["status"], "ok")
        with self.assertRaises(KnowledgeBackendError):
            KnowledgeHubService(FakeStore(), FailingEmbedder(), Settings()).health()


class CuratedRetrievalFailsLoudTests(unittest.TestCase):
    def test_curated_query_raises_instead_of_empty(self):
        try:
            from rag.errors import RagBackendError
            from rag.retrieval import RAGService
        except ImportError as exc:  # httpx / requests missing in a bare sandbox
            self.skipTest(f"rag.retrieval needs optional deps: {exc}")
        svc = RAGService.__new__(RAGService)

        class Boom:
            def query(self, **kwargs):
                raise ConnectionError("down")

        with self.assertRaises(RagBackendError):
            svc._query(Boom(), [0.0], {}, 5)


if __name__ == "__main__":
    unittest.main()
