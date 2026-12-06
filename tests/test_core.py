from __future__ import annotations

import copy
import hashlib
import json
import shutil
from pathlib import Path

import pytest
import yaml

from rag.chunking import chunks
from rag.embeddings import OllamaEmbeddings
from rag.ingestion import ingest
from rag.models import ApplicationContext
from rag.policy import AgentRetrievalPolicyService, consumer_metadata_key
from rag.portability import export_collection, import_collection
from rag.profile import ProfileService
from rag.retrieval import RAGService
from rag.validation import validate_pack
from tests.fakes import DeterministicEmbedder, FakeStore

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "applications" / "digital_withdrawal"
PACK = APP / "rag_ingestion_pack"
PROFILE = APP / "application_profile.yaml"
MATRIX = PACK / "manifests" / "agent_retrieval_matrix.csv"


def _validated():
    return validate_pack(PACK, PROFILE)


def test_profile_manifest_schema_hash_and_policy_validation():
    context, manifest, docs = _validated()
    assert context.application_id == "DIGITAL_WITHDRAWAL"
    assert context.collection_name == "digital_withdrawal"
    assert context.rag_scope_id == "digital_withdrawal"
    assert len(docs) == 13
    assert len({doc["document_id"] for doc in docs}) == 13
    policies = AgentRetrievalPolicyService(MATRIX, docs).all()
    assert [p.agent_id for p in policies] == ["SDLC-01", "SDLC-02", "SDLC-03", "SDLC-04", "SDLC-05"]
    assert manifest["profile_ingest_into_rag"] is False
    assert manifest["change_request_ingest_into_baseline_rag"] is False


def test_default_corpus_produces_220_chunks():
    _, _, docs = _validated()
    total = 0
    for doc in docs:
        total += len(chunks((PACK / doc["file"]).read_text(encoding="utf-8-sig"), 900, 140))
    assert total == 220


def test_hierarchical_heading_path_and_invalid_overlap():
    result = chunks("# Security\nA\n## Identity\nB\n### Authentication\nC\n", size=80, overlap=5)
    paths = [heading for heading, _ in result]
    assert "Security" in paths
    assert "Security > Identity" in paths
    assert "Security > Identity > Authentication" in paths
    with pytest.raises(ValueError):
        chunks("hello", size=10, overlap=10)


def test_profile_mismatch():
    with pytest.raises(ValueError):
        ProfileService().load(PROFILE, {"application_id": "OTHER", "application_version": "v1"})


def test_baseline_has_no_change_request_or_legacy_sdlc_markers():
    _, _, docs = _validated()
    forbidden = ["beneficiary nomination", "/api/sdlc", "sdlc_runs", "sdlcfactory", "sdlcruntime"]
    for doc in docs:
        text = (PACK / doc["file"]).read_text(encoding="utf-8-sig").lower()
        assert all(term not in text for term in forbidden), f"Forbidden baseline term in {doc['document_id']}"


def test_ollama_dimension_validation(monkeypatch):
    class Response:
        def raise_for_status(self):
            return None
        def json(self):
            return {"embeddings": [[0.0] * 3]}
    monkeypatch.setattr("rag.embeddings.requests.post", lambda *args, **kwargs: Response())
    with pytest.raises(ValueError, match="dimension"):
        OllamaEmbeddings().embed(["test"])


def test_ingestion_idempotency_metadata_and_agent_scalar_filter():
    store = FakeStore()
    embedder = DeterministicEmbedder()
    first = ingest(PACK, PROFILE, store=store, embedder=embedder)
    assert first["documents"] == 13
    assert first["updated"] == 13
    assert first["unchanged"] == 0
    assert first["chunks"] == 220
    second = ingest(PACK, PROFILE, store=store, embedder=embedder)
    assert second["updated"] == 0
    assert second["unchanged"] == 13
    assert store.collection("digital_withdrawal", False).count() == 220
    rows = store.collection("digital_withdrawal", False).get(include=["metadatas"])
    sample = rows["metadatas"][0]
    for field in (
        "application_id", "application_version", "rag_scope_id", "document_id", "title",
        "knowledge_category", "canonicality", "source_path", "source_paths", "content_sha256",
        "chunk_id", "chunk_index", "heading_path", "section", "sensitivity", "synthetic_only",
        "consumer_agents",
    ):
        assert field in sample
    assert any(key.startswith("consumer_sdlc_") for key in sample)


def test_changed_document_reingests_and_removes_stale_chunks(tmp_path):
    temp_app = tmp_path / "digital_withdrawal"
    shutil.copytree(APP, temp_app)
    temp_pack = temp_app / "rag_ingestion_pack"
    temp_profile = temp_app / "application_profile.yaml"
    store = FakeStore()
    embedder = DeterministicEmbedder()
    ingest(temp_pack, temp_profile, store=store, embedder=embedder)
    col = store.collection("digital_withdrawal", False)
    before = set(col.get(where={"document_id": "DW-KB-001"}, include=[])['ids'])

    doc_path = temp_pack / "knowledge" / "DW-KB-001_business_context_and_capabilities.md"
    doc_path.write_text(doc_path.read_text(encoding="utf-8-sig") + "\n\n## Controlled Update\nUnique refresh evidence.\n", encoding="utf-8")
    manifest_path = temp_pack / "manifests" / "rag_ingestion_manifest.yaml"
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8-sig"))
    for doc in manifest["documents"]:
        if doc["document_id"] == "DW-KB-001":
            doc["content_sha256"] = hashlib.sha256(doc_path.read_bytes()).hexdigest()
    manifest_path.write_text(yaml.safe_dump(manifest, sort_keys=False, allow_unicode=True), encoding="utf-8")

    stats = ingest(temp_pack, temp_profile, store=store, embedder=embedder)
    assert stats["updated"] == 1
    assert stats["unchanged"] == 12
    after = set(col.get(where={"document_id": "DW-KB-001"}, include=[])['ids'])
    assert after
    assert before != after
    assert not (before - after) & set(col.rows.keys())


def test_agent_policy_matrix_is_runtime_active_and_priority_is_ranked():
    context, _, docs = _validated()
    store = FakeStore()
    col = store.collection("digital_withdrawal")
    embedder = DeterministicEmbedder()
    vector = embedder.embed(["same evidence"])[0]
    base = {
        "application_id": context.application_id,
        "application_version": context.application_version,
        "rag_scope_id": context.rag_scope_id,
        "title": "Evidence",
        "knowledge_category": "business_context",
        "canonicality": "curated",
        "section": "Test",
        "heading_path": "Test",
        "source_path": "test.md",
        "source_paths": "[]",
        "content_sha256": "a" * 64,
        "consumer_agents": json.dumps(["SDLC-01"]),
        consumer_metadata_key("SDLC-01"): True,
    }
    priority = dict(base, document_id="DW-KB-001", chunk_id="p")
    nonpriority = dict(base, document_id="DW-KB-008", chunk_id="n")
    col.upsert(ids=["p", "n"], documents=["same evidence", "same evidence"], embeddings=[vector, vector], metadatas=[priority, nonpriority])

    service = RAGService(store=store, embedder=embedder, policy_path=MATRIX, documents=docs)
    result = service.retrieve(context, "SDLC-01", "same evidence", top_k=2)
    assert result[0]["document_id"] == "DW-KB-001"
    assert result[0]["policy_priority"] is True
    assert result[1]["document_id"] == "DW-KB-008"
    assert result[1]["policy_priority"] is False
    with pytest.raises(ValueError, match="No RAG retrieval policy"):
        service.retrieve(context, "SDLC-99", "test")


def test_application_scope_and_agent_allow_list_prevent_leakage():
    context, _, docs = _validated()
    store = FakeStore()
    col = store.collection("digital_withdrawal")
    embedder = DeterministicEmbedder()
    vector = embedder.embed(["security"])[0]
    good = {
        "application_id": "DIGITAL_WITHDRAWAL", "application_version": context.application_version,
        "rag_scope_id": "digital_withdrawal", "document_id": "DW-KB-007", "chunk_id": "good",
        "title": "Security", "knowledge_category": "security_governance", "canonicality": "curated",
        "section": "Security", "heading_path": "Security", "source_path": "good.md", "source_paths": "[]",
        "content_sha256": "a" * 64, "consumer_agents": json.dumps(["SDLC-04"]), consumer_metadata_key("SDLC-04"): True,
    }
    foreign = dict(good, application_id="OTHER_APP", rag_scope_id="other", chunk_id="foreign", document_id="OTHER-1")
    wrong_agent = dict(good, chunk_id="wrong-agent", consumer_agents=json.dumps(["SDLC-05"]))
    wrong_agent.pop(consumer_metadata_key("SDLC-04"), None)
    wrong_agent[consumer_metadata_key("SDLC-05")] = True
    col.upsert(ids=["good", "foreign", "wrong-agent"], documents=["security"] * 3, embeddings=[vector] * 3, metadatas=[good, foreign, wrong_agent])

    service = RAGService(store=store, embedder=embedder, policy_path=MATRIX, documents=docs)
    result = service.retrieve(context, "SDLC-04", "security", top_k=5)
    assert [item["chunk_id"] for item in result] == ["good"]
    assert all(item["application_id"] == "DIGITAL_WITHDRAWAL" for item in result)


def test_positive_retrieval_and_evidence_contract_from_ingested_corpus():
    context, _, docs = _validated()
    store = FakeStore()
    embedder = DeterministicEmbedder()
    ingest(PACK, PROFILE, store=store, embedder=embedder)
    service = RAGService(store=store, embedder=embedder, policy_path=MATRIX, documents=docs)
    result = service.retrieve(context, "SDLC-04", "SQLite persistence audit API security", top_k=5)
    assert result
    required = {
        "document_id", "chunk_id", "title", "knowledge_category", "retrieved_text", "distance",
        "relevance_score", "canonicality", "section", "heading_path", "source_provenance",
        "source_path", "application_id", "application_version", "rag_scope_id", "policy_priority",
        "retrieval_policy_agent", "retrieval_goal",
    }
    assert required <= set(result[0])
    assert all(item["application_id"] == "DIGITAL_WITHDRAWAL" for item in result)
    assert all(item["retrieval_policy_agent"] == "SDLC-04" for item in result)


def test_logical_export_import_round_trip_and_context_validation(tmp_path):
    context, _, _ = _validated()
    store = FakeStore()
    embedder = DeterministicEmbedder()
    ingest(PACK, PROFILE, store=store, embedder=embedder)
    output = tmp_path / "digital_withdrawal_export.json"
    count = export_collection(
        store,
        "digital_withdrawal",
        output,
        application_context=context,
        manifest_path=PACK / "manifests" / "rag_ingestion_manifest.yaml",
        profile_path=PROFILE,
    )
    assert count == 220
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["format"] == "sel-sdlc-rag-logical-v2"
    assert payload["build_metadata"]["application_id"] == "DIGITAL_WITHDRAWAL"
    assert payload["build_metadata"]["embedding_model"] == "mxbai-embed-large"
    assert payload["build_metadata"]["embedding_dimension"] == 1024
    assert payload["records_sha256"]

    target = FakeStore()
    imported = import_collection(target, output, expected_context=context)
    assert imported == 220
    assert target.collection("digital_withdrawal", False).count() == 220

    other = ApplicationContext("OTHER", "Other", context.application_version, "other", "", "", "", "", "", "other")
    with pytest.raises(ValueError, match="application_id mismatch"):
        import_collection(FakeStore(), output, expected_context=other)


def test_destructive_operations_require_explicit_collection_confirmation(tmp_path):
    store = FakeStore()
    embedder = DeterministicEmbedder()
    ingest(PACK, PROFILE, store=store, embedder=embedder)
    with pytest.raises(ValueError, match="destructive"):
        ingest(PACK, PROFILE, store=store, embedder=embedder, rebuild=True)

    context, _, _ = _validated()
    output = tmp_path / "export.json"
    export_collection(store, "digital_withdrawal", output, application_context=context)
    with pytest.raises(ValueError, match="destructive"):
        import_collection(FakeStore(), output, collection="digital_withdrawal", replace=True, expected_context=context)
