"""External agent-specific RAG retrieval policy loader and validator."""
from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any

from .models import AgentRetrievalPolicy


def consumer_metadata_key(agent_id: str) -> str:
    """Map an external agent id to a Chroma-compatible scalar metadata key."""
    return "consumer_" + re.sub(r"[^a-z0-9]+", "_", agent_id.lower()).strip("_")


class AgentRetrievalPolicyService:
    def __init__(self, path: str | Path, documents: list[dict[str, Any]] | None = None):
        self.path = Path(path)
        self._documents = documents or []
        self._policies = self._load()
        if self._documents:
            self._validate_against_documents()

    def _load(self) -> dict[str, AgentRetrievalPolicy]:
        if not self.path.is_file():
            raise ValueError(f"Agent retrieval matrix not found: {self.path}")
        by_doc = {d["document_id"]: d for d in self._documents}
        result: dict[str, AgentRetrievalPolicy] = {}
        with self.path.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                agent = (row.get("agent") or "").strip()
                if not agent:
                    raise ValueError("Agent retrieval matrix contains blank agent id")
                if agent in result:
                    raise ValueError(f"Duplicate retrieval policy for {agent}")
                priority_ids = tuple(x.strip() for x in (row.get("priority_rag_documents") or "").split(";") if x.strip())
                priority_categories = tuple(dict.fromkeys(
                    by_doc[x]["knowledge_category"] for x in priority_ids if x in by_doc
                ))
                result[agent] = AgentRetrievalPolicy(
                    agent_id=agent,
                    name=(row.get("name") or "").strip(),
                    direct_input=(row.get("direct_input") or "").strip(),
                    priority_document_ids=priority_ids,
                    priority_categories=priority_categories,
                    knowledge_needed=(row.get("knowledge_needed") or "").strip(),
                    retrieval_goal=(row.get("retrieval_goal") or "").strip(),
                )
        if not result:
            raise ValueError("Agent retrieval matrix is empty")
        return result

    def _validate_against_documents(self) -> None:
        docs = {d["document_id"]: d for d in self._documents}
        policy_agents = set(self._policies)
        for document in self._documents:
            for consumer in document.get("consumer_agents", []):
                if consumer not in policy_agents:
                    raise ValueError(f"{document['document_id']}: consumer agent {consumer} has no retrieval policy")
        for agent, policy in self._policies.items():
            allowed_docs = [d for d in self._documents if agent in d.get("consumer_agents", [])]
            if not allowed_docs:
                raise ValueError(f"{agent}: no manifest documents permit this agent")
            if not policy.priority_document_ids:
                raise ValueError(f"{agent}: retrieval policy has no priority documents")
            for document_id in policy.priority_document_ids:
                if document_id not in docs:
                    raise ValueError(f"{agent}: unknown priority document {document_id}")
                if agent not in docs[document_id].get("consumer_agents", []):
                    raise ValueError(
                        f"{agent}: priority document {document_id} is not permitted by manifest consumer_agents"
                    )

    def get(self, agent_id: str) -> AgentRetrievalPolicy:
        try:
            return self._policies[agent_id]
        except KeyError as exc:
            raise ValueError(f"No RAG retrieval policy defined for agent {agent_id}") from exc

    def all(self) -> list[AgentRetrievalPolicy]:
        return list(self._policies.values())
