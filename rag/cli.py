"""PowerShell-friendly CLI for validation, ingestion, retrieval and portability."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from .core import (
    AgentRetrievalPolicyService,
    ChromaStore,
    OllamaEmbeddings,
    RAGService,
    export_collection,
    import_collection,
    ingest,
    validate_pack,
)
from .ingestion import flush_documents, replace_document
from .eval import evaluate_rag_dataset


def _paths(application: str):
    app = Path("applications") / application
    profile = app / "application_profile.yaml"
    pack = app / "rag_ingestion_pack"
    matrix = pack / "manifests" / "agent_retrieval_matrix.csv"
    manifest_path = pack / "manifests" / "rag_ingestion_manifest.yaml"
    return app, profile, pack, matrix, manifest_path


def _service(store, matrix, documents):
    return RAGService(store=store, policy_path=matrix, documents=documents)


def _policy_json(policy):
    return {
        "agent_id": policy.agent_id,
        "name": policy.name,
        "direct_input": policy.direct_input,
        "priority_document_ids": list(policy.priority_document_ids),
        "priority_categories": list(policy.priority_categories),
        "knowledge_needed": policy.knowledge_needed,
        "retrieval_goal": policy.retrieval_goal,
    }


def main():
    parser = argparse.ArgumentParser(description="Generic SEL SDLC application-scoped Chroma RAG")
    parser.add_argument(
        "command",
        choices=[
            "validate", "health", "collections", "policy", "ingest", "rebuild",
            "flush-doc", "replace-doc", "query", "inspect", "export", "import", "smoke", "eval",
        ],
    )
    parser.add_argument("--application", default=os.environ.get("DEFAULT_APPLICATION", ""))
    parser.add_argument("--agent", default="SDLC-04")
    parser.add_argument("--query", default="What are the current SQLite persistence and API patterns?")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--file", default="application_rag_export.json")
    parser.add_argument("--collection")
    parser.add_argument("--replace", action="store_true")
    parser.add_argument("--confirm-collection")
    parser.add_argument("--all-agents", action="store_true")
    parser.add_argument("--old-docs", help="Comma-separated document_ids to flush/replace")
    parser.add_argument("--new-docs", help="Comma-separated replacement document_ids to ingest")
    parser.add_argument("--eval-file", default="eval_dataset.json", help="Path to RAG evaluation dataset JSON/YAML")

    args = parser.parse_args()

    if not args.application:
        raise SystemExit("Specify --application or set DEFAULT_APPLICATION in .env")
    app, profile, pack, matrix, manifest_path = _paths(args.application)
    if not app.is_dir():
        raise SystemExit(f"Application onboarding folder not found: {app}")

    context, manifest, documents = validate_pack(pack, profile)
    collection_name = args.collection or context.collection_name or manifest["collection"]
    policy_service = AgentRetrievalPolicyService(matrix, documents)

    if args.command == "validate":
        payload = {
            "application_id": context.application_id,
            "application_version": context.application_version,
            "rag_scope_id": context.rag_scope_id,
            "collection": context.collection_name,
            "enabled_documents": len(documents),
            "retrieval_policies": [policy.agent_id for policy in policy_service.all()],
            "profile_ingest_into_rag": manifest["profile_ingest_into_rag"],
            "change_request_ingest_into_baseline_rag": manifest["change_request_ingest_into_baseline_rag"],
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return

    if args.command == "policy":
        if args.all_agents:
            print(json.dumps([_policy_json(policy) for policy in policy_service.all()], indent=2, ensure_ascii=False))
        else:
            print(json.dumps(_policy_json(policy_service.get(args.agent)), indent=2, ensure_ascii=False))
        return

    store = ChromaStore()

    if args.command == "health":
        vector = OllamaEmbeddings().embed(["SEL SDLC RAG health check"])[0]
        collections = store.client.list_collections()
        names = [getattr(item, "name", str(item)) for item in collections]
        print(json.dumps({"ollama_embedding_dimension": len(vector), "chroma_reachable": True, "collections": sorted(names)}, indent=2))
        return

    if args.command == "collections":
        collections = store.client.list_collections()
        result = []
        for item in collections:
            if isinstance(item, str):
                result.append({"name": item})
            else:
                result.append({"name": getattr(item, "name", str(item)), "metadata": getattr(item, "metadata", None)})
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return

    if args.command in ("ingest", "rebuild"):
        print(
            json.dumps(
                ingest(
                    pack,
                    profile,
                    store=store,
                    rebuild=args.command == "rebuild",
                    confirm_collection=args.confirm_collection,
                ),
                indent=2,
            )
        )
        return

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



    if args.command in ("query", "smoke"):
        service = _service(store, matrix, documents)
        if args.command == "smoke" and args.all_agents:
            report = []
            for policy in policy_service.all():
                query = policy.knowledge_needed or policy.retrieval_goal
                result = service.retrieve(context, policy.agent_id, query, args.top_k, collection=collection_name)
                if not result:
                    raise SystemExit(f"Smoke failed: no evidence for {policy.agent_id}")
                if any(item["application_id"] != context.application_id or item["rag_scope_id"] != context.rag_scope_id for item in result):
                    raise SystemExit(f"Smoke failed: scope leakage for {policy.agent_id}")
                report.append(
                    {
                        "agent": policy.agent_id,
                        "name": policy.name,
                        "result_count": len(result),
                        "top_documents": [item["document_id"] for item in result],
                        "priority_hits": sum(1 for item in result if item["policy_priority"]),
                    }
                )
            print(json.dumps(report, indent=2, ensure_ascii=False))
            return

        result = service.retrieve(context, args.agent, args.query, args.top_k, collection=collection_name)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        if args.command == "smoke":
            if not result:
                raise SystemExit("Smoke failed: no evidence")
            if any(item["application_id"] != context.application_id or item["rag_scope_id"] != context.rag_scope_id for item in result):
                raise SystemExit("Smoke failed: scope leakage")
        return

    if args.command == "export":
        count = export_collection(
            store,
            collection_name,
            args.file,
            application_context=context,
            manifest_path=manifest_path,
            profile_path=profile,
        )
        print(f"Exported chunks: {count}")
        return

    if args.command == "import":
        count = import_collection(
            store,
            args.file,
            collection=collection_name,
            replace=args.replace,
            confirm_collection=args.confirm_collection,
            expected_context=context,
        )
        print(f"Imported chunks: {count}")
        return


if __name__ == "__main__":
    main()
