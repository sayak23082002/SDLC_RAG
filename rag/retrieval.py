"""Application-scoped and agent-policy-aware semantic retrieval service."""
from __future__ import annotations

import re
from .vectorstore import ChromaStore, partition_collection_name

import json
from pathlib import Path
from typing import Any

from .config import Settings
from .errors import RagBackendError
from .embeddings import OllamaEmbeddings
from .policy import AgentRetrievalPolicyService, consumer_metadata_key
from .vectorstore import ChromaStore


_TOKEN_RE = re.compile(r"[a-z0-9_]{2,}")

def _lexical_overlap_score(query: str, text: str, heading_path: str) -> float:
    q_tokens = set(_TOKEN_RE.findall(query.lower()))
    if not q_tokens:
        return 0.0
    doc_tokens = set(_TOKEN_RE.findall(f"{heading_path} {text}".lower()))
    return len(q_tokens & doc_tokens) / len(q_tokens)


class RAGService:
    def __init__(self, store=None, embedder=None, policy_path=None, documents=None, settings: Settings | None = None):
        self.settings = settings or Settings.from_env()
        self.store = store or ChromaStore(settings=self.settings)
        self.embedder = embedder or OllamaEmbeddings(settings=self.settings)
        self._documents = documents or []
        if policy_path is None:
            raise ValueError("RAGService requires an external agent retrieval policy matrix")
        self.policy_service = AgentRetrievalPolicyService(policy_path, documents or [])

    def policy(self, agent_id: str):
        return self.policy_service.get(agent_id)

    def _allowed_collections(self, base_collection: str, agent_id: str) -> list[str]:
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
        try:
            response = collection.query(
                query_embeddings=[vector],
                n_results=n_results,
                where=where,
                include=["documents", "metadatas", "distances"],
            )
        except Exception as exc:  # CP policy: a backend failure must never look like "no results"
            raise RagBackendError(f"Chroma query failed: {type(exc).__name__}: {exc}") from exc
        ids_list = (response.get("ids") or [[]])[0]
        docs_list = (response.get("documents") or [[]])[0]
        metas_list = (response.get("metadatas") or [[]])[0]
        dists_list = (response.get("distances") or [[]])[0]
        return [
            (id_, text, metadata, float(distance))
            for id_, text, metadata, distance in zip(ids_list, docs_list, metas_list, dists_list)
        ]

    def retrieve(self, application_context, agent_id: str, query: str, top_k: int = 5, collection: str | None = None):
        if top_k < 1:
            raise ValueError("top_k must be positive")
        if not query or not query.strip():
            raise ValueError("query must not be blank")

        policy = self.policy_service.get(agent_id)
        base_collection = collection or application_context.collection_name or application_context.rag_scope_id
        target_collections = self._allowed_collections(base_collection, agent_id)
        if not target_collections:
            return []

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
            for row in self._query(col, vector, base_where, pool):
                if row[3] <= self.settings.max_cosine_distance:
                    existing = candidates.get(row[0])
                    if existing is None or row[3] < existing[3]:
                        candidates[row[0]] = row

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
