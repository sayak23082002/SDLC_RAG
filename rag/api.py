"""FastAPI router with a unified multi-file document ingestion & lifecycle pipeline endpoint.

Exposes:
  1. POST /v1/rag/pipeline/execute -> Unified file upload + lifecycle controller (onboard, replace, ingest, flush, reload)
  2. POST /v1/rag/retrieve         -> Agent-scoped hybrid evidence retrieval
  3. POST /v1/rag/eval             -> Production RAG evaluation suite (MRR, nDCG@K, Recall@K, Precision@K)
"""
# from __future__ import annotations

import csv
import os
from pathlib import Path
from typing import Literal, Any
import yaml
from fastapi.openapi.utils import get_openapi

from fastapi import APIRouter, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .errors import RagBackendError
from .eval import evaluate_rag_dataset
from .knowledge_api import create_knowledge_router
from .ingestion import flush_documents, ingest, replace_document
from .parsers import convert_file_to_markdown
from .runtime import ApplicationRAGRuntime
from .validation import digest

class OrchestratorQueryRequest(BaseModel):
    agent_id: str
    query: str
    top_k: int = 5


class OrchestratorEnvelopeRequest(BaseModel):
    agent_id: str
    direct_input: Any = None
    retrieval_focus: str | None = None
    retrieval_queries: list[str] | None = None
    run_id: str | None = None
    stage_execution_id: str | None = None

class RetrieveRequest(BaseModel):
    """Payload for agent-scoped semantic/hybrid evidence retrieval."""
    agent_id: str = Field(default="SDLC-04", description="Consumer SDLC agent ID (e.g., SDLC-01 .. SDLC-05)")
    query: str = Field(..., description="Natural language or technical search query")
    top_k: int = Field(default=5, ge=1, le=50, description="Maximum number of evidence chunks to return")


class EvalRequest(BaseModel):
    """Payload to run the RAG evaluation benchmark suite via API."""
    dataset_path: str = Field(
        default="applications/digital_withdrawal/rag_ingestion_pack/manifests/eval_dataset.json",
        description="Path to evaluation dataset JSON/YAML",
    )


def _stage_uploaded_files_into_pack(
    runtime: ApplicationRAGRuntime,
    uploaded_files: list[tuple[str, bytes]],
    target_folder: str,
    document_ids: list[str],
    titles: list[str],
    knowledge_category: str,
    module_id: str | None,
    version: str,
    consumer_agents: list[str],
    priority_for_agents: list[str],
    canonicality: str,
    sensitivity: str,
    synthetic_only: bool,
    supersedes_ids: list[str],
) -> list[dict[str, str]]:
    """Convert uploaded files (.pdf, .docx, .pptx, .xlsx, .csv, .txt, .md) to Markdown and update pack manifests."""
    manifest_data = yaml.safe_load(runtime.manifest_path.read_text(encoding="utf-8-sig"))
    docs_list = manifest_data.get("documents") or []

    # Disable any superseded document IDs in the manifest so they aren't re-ingested later
    superseded_set = set(supersedes_ids)
    for existing_doc in docs_list:
        if existing_doc.get("document_id") in superseded_set:
            existing_doc["enabled"] = False

    staged_records: list[dict[str, str]] = []
    for idx, (orig_filename, raw_bytes) in enumerate(uploaded_files):
        # Assign explicit document_id/title if provided, or derive cleanly from the filename
        stem = Path(orig_filename).stem
        doc_id = document_ids[idx] if idx < len(document_ids) else stem.upper().replace("_", "-").replace(" ", "-")
        doc_title = titles[idx] if idx < len(titles) else stem.replace("_", " ").replace("-", " ").title()

        # Convert binary/office formats (.pdf, .docx, .xlsx, .pptx, .csv, .txt) into structured Markdown
        md_text = convert_file_to_markdown(orig_filename, raw_bytes, title=doc_title)
        md_bytes = md_text.encode("utf-8")
        content_hash = digest(md_bytes)

        # Save normalized .md file inside curated `docs/` or `knowledge/` directory
        rel_md_path = Path(target_folder) / f"{doc_id}.md"
        abs_md_path = runtime.pack_path / rel_md_path
        abs_md_path.parent.mkdir(parents=True, exist_ok=True)
        abs_md_path.write_bytes(md_bytes)

        new_entry = {
            "ingestion_order": len(docs_list) + 1,
            "enabled": True,
            "file": str(rel_md_path).replace("\\", "/"),
            "collection": manifest_data["collection"],
            "document_id": doc_id,
            "title": doc_title,
            "knowledge_category": knowledge_category,
            "module_id": module_id or knowledge_category,
            "version": version,
            "consumer_agents": consumer_agents,
            "canonicality": canonicality,
            "source_paths": [f"uploaded:{orig_filename}"],
            "content_sha256": content_hash,
            "sensitivity": sensitivity,
            "synthetic_only": synthetic_only,
        }
        if supersedes_ids:
            new_entry["supersedes_document_ids"] = supersedes_ids

        # Update existing manifest entry in-place if document_id matches, otherwise append
        replaced_entry = False
        for m_idx, existing_doc in enumerate(docs_list):
            if existing_doc.get("document_id") == doc_id:
                new_entry["ingestion_order"] = existing_doc.get("ingestion_order", m_idx + 1)
                docs_list[m_idx] = new_entry
                replaced_entry = True
                break
        if not replaced_entry:
            docs_list.append(new_entry)

        staged_records.append(
            {
                "original_filename": orig_filename,
                "staged_markdown_path": str(rel_md_path).replace("\\", "/"),
                "document_id": doc_id,
                "content_sha256": content_hash,
            }
        )

    # Write updated rag_ingestion_manifest.yaml
    manifest_data["documents"] = docs_list
    runtime.manifest_path.write_text(
        yaml.safe_dump(manifest_data, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )

    # Update agent_retrieval_matrix.csv if priority agents or superseded docs were specified
    new_doc_ids = [r["document_id"] for r in staged_records]
    if priority_for_agents or superseded_set:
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
            if agent in priority_for_agents:
                for d_id in new_doc_ids:
                    if d_id not in current_pri:
                        current_pri.append(d_id)
            row["priority_rag_documents"] = "; ".join(current_pri)

        with runtime.policy_path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

    return staged_records


def create_rag_router(runtime: ApplicationRAGRuntime) -> APIRouter:
    """Create a FastAPI APIRouter with root orchestrator routes and /v1/rag admin routes."""
    router = APIRouter(tags=["sel-sdlc-rag"])

    # --- Routes called directly by orchestrator's rag_runtime.py ---

    @router.get("/health")
    def orchestrator_health():
        """Health endpoint expected by rag_runtime.preflight()."""
        return {"status": "ok", "application_id": runtime.context.application_id}

    @router.get("/applications/{app_name}/validate")
    def orchestrator_validate(app_name: str):
        """Validation endpoint expected by rag_runtime.preflight()."""
        runtime.reload_if_changed()
        return {
            "status": "valid",
            "application_id": runtime.context.application_id,
            "rag_scope_id": runtime.context.rag_scope_id,
            "enabled_documents": len(runtime.documents),
        }

    @router.get("/applications/{app_name}/policies/{agent_id}")
    def orchestrator_policy(app_name: str, agent_id: str):
        """Policy endpoint expected by RAGClient.get_policy()."""
        try:
            runtime.reload_if_changed()
            p = runtime.rag_service.policy(agent_id)
            return {
                "agent_id": p.agent_id,
                "name": p.name,
                "direct_input": p.direct_input,
                "priority_document_ids": list(p.priority_document_ids),
                "priority_categories": list(p.priority_categories),
                "knowledge_needed": p.knowledge_needed,
                "retrieval_goal": p.retrieval_goal,
            }
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/applications/{app_name}/query")
    def orchestrator_query(app_name: str, req: OrchestratorQueryRequest):
        """Query endpoint expected by RAGClient.query() and supplement_envelope()."""
        try:
            results = runtime.retrieve(agent_id=req.agent_id, query=req.query, top_k=req.top_k)
            return {"status": "ok", "count": len(results), "results": results}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/applications/{app_name}/envelope")
    def orchestrator_envelope(app_name: str, req: OrchestratorEnvelopeRequest):
        """Stage envelope endpoint expected by RAGClient.envelope() and fetch_envelope()."""
        try:
            runtime.reload_if_changed()
            policy = runtime.rag_service.policy(req.agent_id)
            queries = [q.strip() for q in (req.retrieval_queries or []) if q and q.strip()]
            if not queries:
                fallback_q = req.retrieval_focus or policy.knowledge_needed or policy.retrieval_goal
                queries = [fallback_q]

            combined: list[dict[str, Any]] = []
            seen: set[tuple[str, str]] = set()
            for q in queries:
                for item in runtime.retrieve(agent_id=req.agent_id, query=q, top_k=5):
                    key = (str(item.get("document_id") or ""), str(item.get("chunk_id") or ""))
                    if key not in seen:
                        seen.add(key)
                        combined.append(item)

            if not combined:
                return {
                    "rag_status": "empty",
                    "rag_evidence": [],
                    "diagnostic": f"No matching evidence found in ChromaDB for {req.agent_id}. Ensure pack is ingested.",
                }

            # Format evidence block matching rag_runtime.evidence_text()
            formatted_blocks = [
                f"[{ev['document_id']}#{ev['chunk_id']}] {ev['title']} | {ev['knowledge_category']} | {ev['heading_path']}\n{ev['retrieved_text']}"
                for ev in combined
            ]
            return {
                "rag_status": "ready",
                "rag_evidence": combined,
                "rag_evidence_block": "\n\n".join(formatted_blocks),
                "rag_metadata": {
                    "application_id": runtime.context.application_id,
                    "rag_scope_id": runtime.context.rag_scope_id,
                    "agent_id": req.agent_id,
                    "run_id": req.run_id,
                    "stage_execution_id": req.stage_execution_id,
                    "queries_executed": queries,
                    "evidence_count": len(combined),
                },
            }
        except ValueError as exc:
            raise HTTPException(status_code=422, detail={"rag_status": "error", "diagnostic": str(exc)}) from exc

    @router.post("/v1/rag/pipeline/execute")
    async def execute_pipeline_endpoint(
        action: Literal["onboard", "replace", "ingest", "flush", "reload"] = Form(
            default="onboard",
            description="Select execution flow: onboard (upload & ingest files), replace (swap old docs with uploaded/new docs), ingest (sync pack), flush (delete old_document_ids), reload (hot-reload CSV/YAML).",
        ),
        files: list[UploadFile] = File(
            default=[],
            description="Upload one or multiple files (.pdf, .docx, .pptx, .xlsx, .xls, .csv, .txt, .md)",
        ),
        target_folder: Literal["knowledge", "docs"] = Form(
            default="knowledge",
            description="Curated pack folder where converted Markdown files are stored",
        ),
        document_ids: str = Form(
            default="",
            description="Optional comma-separated document_ids matching uploaded files (or new_document_ids for replace). Derived from filename if blank.",
        ),
        titles: str = Form(
            default="",
            description="Optional comma-separated human-readable titles matching uploaded files. Derived from filename if blank.",
        ),
        old_document_ids: str = Form(
            default="",
            description="Comma-separated expired document_ids to evict (Required for 'flush' and 'replace' actions, e.g. 'DW-KB-007')",
        ),
        knowledge_category: str = Form(
            default="solution_design",
            description="Category for physical HNSW collection partitioning (e.g. security, solution_design, architecture)",
        ),
        module_id: str = Form(
            default="",
            description="Optional logical module key; defaults to knowledge_category if blank",
        ),
        version: str = Form(default="1.0", description="Document version tag embedded into deterministic chunk_id"),
        consumer_agents: str = Form(
            default="SDLC-01,SDLC-02,SDLC-03,SDLC-04,SDLC-05",
            description="Comma-separated allowed SDLC agents",
        ),
        priority_for_agents: str = Form(
            default="",
            description="Optional comma-separated agents that prioritize these documents in agent_retrieval_matrix.csv",
        ),
        canonicality: Literal["canonical_curated", "curated", "supporting_curated"] = Form(
            default="curated",
            description="Evidence authority tier",
        ),
        sensitivity: str = Form(default="synthetic_or_masked"),
        synthetic_only: bool = Form(default=True),
        rebuild: bool = Form(default=False, description="Only for action='ingest': wipe and rebuild all partitions"),
        confirm_collection: str = Form(default="", description="Required when rebuild=True"),
    ):
        """Unified multi-file upload and RAG lifecycle execution endpoint."""
        try:
            # Parse comma-separated form strings into clean Python lists
            doc_id_list = [x.strip() for x in document_ids.split(",") if x.strip()]
            title_list = [x.strip() for x in titles.split(",") if x.strip()]
            old_doc_list = [x.strip() for x in old_document_ids.split(",") if x.strip()]
            consumer_list = [x.strip() for x in consumer_agents.split(",") if x.strip()]
            priority_list = [x.strip() for x in priority_for_agents.split(",") if x.strip()]

            # Read any uploaded files into memory
            valid_uploads: list[tuple[str, bytes]] = []
            if files:
                for upload in files:
                    if upload.filename:
                        raw = await upload.read()
                        if raw:
                            valid_uploads.append((upload.filename, raw))

            with runtime._lock:
                staged_files: list[dict[str, str]] = []

                # Step 1: If files were uploaded, convert them to Markdown and stage them into the pack manifest
                if valid_uploads:
                    staged_files = _stage_uploaded_files_into_pack(
                        runtime=runtime,
                        uploaded_files=valid_uploads,
                        target_folder=target_folder,
                        document_ids=doc_id_list,
                        titles=title_list,
                        knowledge_category=knowledge_category,
                        module_id=module_id.strip() or None,
                        version=version,
                        consumer_agents=consumer_list,
                        priority_for_agents=priority_list,
                        canonicality=canonicality,
                        sensitivity=sensitivity,
                        synthetic_only=synthetic_only,
                        supersedes_ids=old_doc_list if action in ("replace", "onboard") else [],
                    )
                    # Use the newly staged document IDs for downstream replace/onboard operations
                    active_new_doc_ids = [item["document_id"] for item in staged_files]
                else:
                    active_new_doc_ids = doc_id_list

                # Step 2: Route to the requested execution flow
                if action == "reload":
                    reload_info = runtime.force_reload()
                    return {"action": "reload", "staged_files": staged_files, "runtime_reload": reload_info}

                if action == "flush":
                    if not old_doc_list:
                        raise ValueError("Provide 'old_document_ids' when action='flush'")
                    report = flush_documents(
                        runtime.pack_path,
                        runtime.profile_path,
                        old_doc_list,
                        store=runtime.rag_service.store,
                    )
                    reload_info = runtime.force_reload()
                    return {"action": "flush", "report": report, "runtime_reload": reload_info}

                if action == "replace":
                    if not old_doc_list:
                        raise ValueError("Provide 'old_document_ids' to flush when action='replace'")
                    if not active_new_doc_ids:
                        raise ValueError("Upload replacement files or provide 'document_ids' when action='replace'")
                    report = replace_document(
                        runtime.pack_path,
                        runtime.profile_path,
                        old_document_ids=old_doc_list,
                        new_document_ids=active_new_doc_ids,
                        store=runtime.rag_service.store,
                        embedder=runtime.rag_service.embedder,
                    )
                    reload_info = runtime.force_reload()
                    return {
                        "action": "replace",
                        "staged_files": staged_files,
                        "report": report,
                        "runtime_reload": reload_info,
                    }

                if action in ("onboard", "ingest"):
                    if action == "onboard" and not valid_uploads and not old_doc_list:
                        raise ValueError("Upload one or more files for action='onboard', or switch action to 'ingest'")
                    if old_doc_list and active_new_doc_ids:
                        # If supersedes/old_document_ids were supplied during onboard, run surgical replace
                        report = replace_document(
                            runtime.pack_path,
                            runtime.profile_path,
                            old_document_ids=old_doc_list,
                            new_document_ids=active_new_doc_ids,
                            store=runtime.rag_service.store,
                            embedder=runtime.rag_service.embedder,
                        )
                    else:
                        report = ingest(
                            runtime.pack_path,
                            runtime.profile_path,
                            store=runtime.rag_service.store,
                            embedder=runtime.rag_service.embedder,
                            rebuild=rebuild if action == "ingest" else False,
                            confirm_collection=confirm_collection.strip() or None,
                        )
                    reload_info = runtime.force_reload()
                    return {
                        "action": action,
                        "staged_files": staged_files,
                        "report": report,
                        "runtime_reload": reload_info,
                    }

                raise ValueError(f"Unsupported action: {action}")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/retrieve")
    def retrieve_endpoint(req: RetrieveRequest):
        """Retrieve policy-governed RAG evidence for a specific SDLC agent."""
        try:
            results = runtime.retrieve(agent_id=req.agent_id, query=req.query, top_k=req.top_k)
            return {"count": len(results), "evidence": results}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/eval")
    def evaluate_endpoint(req: EvalRequest):
        """Execute the MRR, nDCG@K, Recall@K, and Precision@K evaluation loop."""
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

    @router.get("/v1/rag/profile")
    @router.get("/applications/{app_name}/profile")
    def get_application_profile_json(app_name: str | None = None) -> dict[str, Any]:
        """Read application_profile.yaml from disk, expand environment variables, and return it as JSON."""
        try:
            profile_file = (
                Path("applications") / app_name / "application_profile.yaml"
                if app_name
                else runtime.profile_path
            )
            if not profile_file.is_file():
                raise HTTPException(
                    status_code=404,
                    detail=f"Application profile not found at {profile_file}",
                )

            raw_text = profile_file.read_text(encoding="utf-8-sig")
            parsed = yaml.safe_load(raw_text)
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Failed to read application_profile.yaml: {exc}") from exc

        if not isinstance(parsed, dict) or not isinstance(parsed.get("application_profile"), dict):
            raise HTTPException(
                status_code=400,
                detail="YAML must contain a top-level 'application_profile' mapping.",
            )

        def _expand_env(node: Any) -> Any:
            if isinstance(node, str):
                expanded = os.path.expandvars(node)
                return expanded.strip() if "\n" in expanded else expanded
            if isinstance(node, list):
                return [_expand_env(item) for item in node]
            if isinstance(node, dict):
                return {str(k): _expand_env(v) for k, v in node.items()}
            return node

        return _expand_env(parsed)

    return router


def create_app() -> FastAPI:
    """ASGI application factory for standalone RAG server deployment."""
    app_name = os.environ.get("DEFAULT_APPLICATION", "digital_withdrawal")
    app_dir = os.path.join("applications", app_name)
    runtime = ApplicationRAGRuntime(app_dir)
    app = FastAPI(
        title="SEL SDLC RAG Service",
        version="2.0.0",
        description="Unified multi-format file upload, lifecycle execution, retrieval, and evaluation API.",
    )
    app.include_router(create_rag_router(runtime))
    # Knowledge Hub (SDLC M18): dynamic run-scoped documents + hybrid retrieval under /v1/knowledge
    app.include_router(create_knowledge_router(lambda: (runtime.rag_service.store, runtime.rag_service.embedder)))

    @app.exception_handler(RagBackendError)
    async def _backend_error_handler(_request, exc: RagBackendError):
        # CP policy: surface backend failures explicitly instead of returning empty / stale evidence
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    def custom_openapi():
        if app.openapi_schema:
            return app.openapi_schema
        schema = get_openapi(
            title=app.title,
            version=app.version,
            description=app.description,
            routes=app.routes,
        )
        # Force OpenAPI 3.0.2 and explicit binary format on `files` so Swagger UI always shows 'Choose File'
        schema["openapi"] = "3.0.2"
        for comp in schema.get("components", {}).get("schemas", {}).values():
            props = comp.get("properties", {})
            if "files" in props:
                props["files"] = {
                    "title": "Files",
                    "type": "array",
                    "items": {"type": "string", "format": "binary"},
                    "description": "Upload one or multiple files (.pdf, .docx, .pptx, .xlsx, .xls, .csv, .txt, .md)",
                }
        app.openapi_schema = schema
        return app.openapi_schema

    app.openapi = custom_openapi
    return app


app = create_app()