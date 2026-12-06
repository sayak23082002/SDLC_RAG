"""Runtime facade used by the SEL orchestrator after resolving an application once."""
from __future__ import annotations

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