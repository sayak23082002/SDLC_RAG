"""HTTP surface of the Knowledge Hub: ``/v1/knowledge/*``.

All handlers are plain ``def`` (FastAPI runs them in its thread pool), so the synchronous Chroma / Ollama
clients never block the event loop of the SDLC service that calls this API over HTTP.

Error mapping (CP policy, nothing is hidden):
    KnowledgeValidationError -> 400    KnowledgeNotFoundError -> 404    RagBackendError -> 503
"""
from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .errors import KnowledgeNotFoundError, KnowledgeValidationError, RagBackendError
from .knowledge import KnowledgeHubService


class IngestDocumentRequest(BaseModel):
    application_id: str
    doc_id: str
    markdown: str = Field(..., min_length=1)
    scope: str = Field(default="global", description="global | run")
    run_id: str | None = None
    doc_type: str = "document"
    title: str | None = None
    version: str = "1"
    source_path: str = ""
    allowed_agents: list[str] = Field(..., min_length=1)
    mark_previous_old: bool = True
    chunk_size: int | None = Field(default=None, ge=200, le=8000)
    return_chunks: bool = Field(default=False, description="include stored chunk texts (used for the audit ledger)")


class SearchRequest(BaseModel):
    application_id: str
    agent_id: str
    query: str
    run_id: str | None = None
    top_k: int = Field(default=5, ge=1, le=50)
    scope: str = "all"
    doc_type: str | None = None
    version: str | None = None
    include_old: bool = False
    doc_ids: list[str] | None = None


class ListDocsRequest(BaseModel):
    application_id: str
    agent_id: str
    run_id: str | None = None
    scope: str = "all"
    doc_type: str | None = None
    version: str | None = None
    include_old: bool = False
    limit: int = Field(default=100, ge=1, le=500)
    offset: int = Field(default=0, ge=0)


class OutlineRequest(BaseModel):
    application_id: str
    agent_id: str
    doc_id: str
    run_id: str | None = None
    scope: str = "all"
    version: str | None = None


class SectionRequest(OutlineRequest):
    section_id: str


class DeleteRunRequest(BaseModel):
    application_id: str
    run_id: str


class DeleteDocumentRequest(BaseModel):
    application_id: str
    doc_id: str
    scope: str = "global"
    run_id: str | None = None
    version: str | None = None


class RebuildRequest(BaseModel):
    application_id: str
    confirm_application: str


def create_knowledge_router(get_deps: Callable[[], tuple[Any, Any]]) -> APIRouter:
    """``get_deps`` returns ``(store, embedder)`` at request time (so a curated-runtime reload is honoured)."""
    router = APIRouter(prefix="/v1/knowledge", tags=["sel-sdlc-knowledge-hub"])

    def service() -> KnowledgeHubService:
        store, embedder = get_deps()
        return KnowledgeHubService(store, embedder)

    def run(fn: Callable[[], Any]) -> Any:
        try:
            return fn()
        except KnowledgeValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except KnowledgeNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except RagBackendError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @router.get("/health")
    def health():
        return run(lambda: service().health())

    @router.post("/documents")
    def ingest_document(req: IngestDocumentRequest):
        return run(lambda: service().ingest(
            req.application_id, req.doc_id, req.markdown, scope=req.scope, run_id=req.run_id,
            doc_type=req.doc_type, title=req.title, version=req.version, source_path=req.source_path,
            allowed_agents=req.allowed_agents, mark_previous_old=req.mark_previous_old,
            chunk_size=req.chunk_size, return_chunks=req.return_chunks))

    @router.post("/documents/list")
    def list_documents(req: ListDocsRequest):
        return run(lambda: service().list_docs(
            req.application_id, req.agent_id, run_id=req.run_id, scope=req.scope, doc_type=req.doc_type,
            include_old=req.include_old, version=req.version, limit=req.limit, offset=req.offset))

    @router.post("/documents/outline")
    def document_outline(req: OutlineRequest):
        return run(lambda: service().outline(
            req.application_id, req.agent_id, req.doc_id, run_id=req.run_id, scope=req.scope,
            version=req.version))

    @router.post("/documents/section")
    def document_section(req: SectionRequest):
        return run(lambda: service().get_section(
            req.application_id, req.agent_id, req.doc_id, req.section_id, run_id=req.run_id, scope=req.scope,
            version=req.version))

    @router.post("/documents/delete")
    def delete_document(req: DeleteDocumentRequest):
        return run(lambda: service().delete_document(
            req.application_id, req.doc_id, scope=req.scope, run_id=req.run_id, version=req.version))

    @router.post("/search")
    def search(req: SearchRequest):
        return run(lambda: service().search(
            req.application_id, req.agent_id, req.query, run_id=req.run_id, top_k=req.top_k, scope=req.scope,
            doc_type=req.doc_type, version=req.version, include_old=req.include_old, doc_ids=req.doc_ids))

    @router.post("/runs/delete")
    def delete_run(req: DeleteRunRequest):
        return run(lambda: service().delete_run(req.application_id, req.run_id))

    @router.post("/rebuild")
    def rebuild(req: RebuildRequest):
        return run(lambda: service().rebuild(req.application_id, req.confirm_application))

    return router
