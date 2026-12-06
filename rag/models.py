"""Stable contracts shared by the orchestrator, ingestion and SEL agent runtime."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ApplicationContext:
    application_id: str
    application_name: str
    application_version: str
    rag_scope_id: str
    business_summary: str
    repository_reference: str
    sdd_reference: str
    security_context: str
    deployment_context: str
    collection_name: str = ""


@dataclass(frozen=True)
class AgentRetrievalPolicy:
    agent_id: str
    name: str
    direct_input: str
    priority_document_ids: tuple[str, ...]
    priority_categories: tuple[str, ...]
    knowledge_needed: str
    retrieval_goal: str
