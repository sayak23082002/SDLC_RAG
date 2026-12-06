"""Validation of application profile, curated RAG pack, metadata and policy controls."""
from __future__ import annotations

import csv
import fnmatch
import hashlib
from pathlib import Path
from typing import Any

from .policy import AgentRetrievalPolicyService
from .profile import ProfileService, load_yaml


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _validate_type(value: Any, type_name: str, label: str) -> None:
    valid = True
    if type_name == "string":
        valid = isinstance(value, str) and bool(value.strip())
    elif type_name == "array[string]":
        valid = isinstance(value, list) and all(isinstance(x, str) and x.strip() for x in value)
    elif type_name == "boolean":
        valid = isinstance(value, bool)
    elif type_name == "integer":
        valid = isinstance(value, int) and not isinstance(value, bool)
    if not valid:
        raise ValueError(f"{label}: expected {type_name}")


def _validate_exclusion_controls(pack: Path, documents: list[dict[str, Any]]) -> None:
    manifests = pack / "manifests"
    catalogue = manifests / "source_catalogue.csv"
    if catalogue.is_file():
        with catalogue.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                raw_ingest = (row.get("raw_ingest") or "").strip().upper()
                if raw_ingest and raw_ingest != "NO":
                    raise ValueError(
                        f"Raw repository ingestion is not permitted by curated-pack policy: {row.get('source_path')}={raw_ingest}"
                    )

    exclusion = manifests / "exclusion_register.csv"
    if exclusion.is_file():
        excluded_patterns: list[str] = []
        with exclusion.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                decision = (row.get("decision") or "").strip().upper()
                if decision.startswith("EXCLUDE"):
                    for item in (row.get("source_or_pattern") or "").split(";"):
                        item = item.strip().replace("\\", "/")
                        if item and ("/" in item or "*" in item):
                            excluded_patterns.append(item)
        for doc in documents:
            file_path = str(doc["file"]).replace("\\", "/")
            for pattern in excluded_patterns:
                if fnmatch.fnmatch(file_path, pattern):
                    raise ValueError(f"Manifest document violates exclusion register: {file_path} matches {pattern}")


def validate_pack(pack: str | Path, profile: str | Path):
    pack = Path(pack)
    manifest_path = pack / "manifests" / "rag_ingestion_manifest.yaml"
    schema_path = pack / "manifests" / "rag_metadata_schema.yaml"
    matrix_path = pack / "manifests" / "agent_retrieval_matrix.csv"
    manifest = load_yaml(manifest_path)
    schema = load_yaml(schema_path)
    context = ProfileService().load(profile, manifest)

    if manifest.get("profile_ingest_into_rag") is not False:
        raise ValueError("Application Profile must not be ingested into baseline semantic RAG")
    if manifest.get("change_request_ingest_into_baseline_rag") is not False:
        raise ValueError("Run-specific Change Requests must not be ingested into baseline RAG")
    if not manifest.get("collection") or not manifest.get("rag_scope_id"):
        raise ValueError("Manifest must define collection and rag_scope_id")

    required = schema.get("required_fields") or {}
    if not isinstance(required, dict):
        raise ValueError("Metadata schema required_fields must be a mapping")

    ids: set[str] = set()
    validated: list[dict[str, Any]] = []
    for document in manifest.get("documents", []):
        if not document.get("enabled", True):
            continue
        expires_at = document.get("expires_at")
        if expires_at:
            from datetime import datetime, timezone
            exp_dt = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) >= exp_dt:
                raise ValueError(
                    f"{document.get('document_id')}: document expired at {expires_at}; flush or replace with a new version"
                )
        document_id = document.get("document_id", "<unknown>")
        for field, definition in required.items():
            if field in ("application_id", "application_version", "rag_scope_id"):
                expected = definition.get("value") if isinstance(definition, dict) else None
                actual = {
                    "application_id": context.application_id,
                    "application_version": context.application_version,
                    "rag_scope_id": context.rag_scope_id,
                }[field]
                if expected is not None and actual != expected:
                    raise ValueError(f"Metadata schema {field} expectation {expected!r} does not match profile/manifest {actual!r}")
                continue
            if field not in document:
                raise ValueError(f"{document_id}: missing required metadata field {field}")
            if isinstance(definition, dict) and definition.get("type"):
                _validate_type(document[field], definition["type"], f"{document_id}.{field}")
            allowed = definition.get("allowed") if isinstance(definition, dict) else None
            if allowed and document[field] not in allowed:
                raise ValueError(f"{document_id}.{field}: value {document[field]!r} not in allowed set")

        for field, definition in (schema.get("recommended_fields") or {}).items():
            if field in document and isinstance(definition, dict) and definition.get("type"):
                _validate_type(document[field], definition["type"], f"{document_id}.{field}")

        if document_id in ids:
            raise ValueError(f"Duplicate document ID: {document_id}")
        ids.add(document_id)

        relative = Path(document["file"])
        if relative.is_absolute() or ".." in relative.parts or relative.suffix.lower() != ".md":
            raise ValueError(f"Unapproved curated document path: {relative}")
        if relative.parts[0] not in {"docs", "knowledge"}:
            raise ValueError(f"Manifest may ingest only curated docs/ or knowledge/ content: {relative}")

        file_path = pack / relative
        if not file_path.is_file():
            raise ValueError(f"Manifest document not found: {relative}")
        actual_hash = digest(file_path.read_bytes())
        if actual_hash != document.get("content_sha256"):
            raise ValueError(f"SHA256 mismatch: {relative}")
        if document.get("collection", manifest["collection"]) != manifest["collection"]:
            raise ValueError(f"Collection mismatch for {document_id}")
        validated.append(document)

    if not validated:
        raise ValueError("No enabled curated documents found")

    _validate_exclusion_controls(pack, validated)
    AgentRetrievalPolicyService(matrix_path, validated)  # validates matrix/document alignment
    return context, manifest, validated
