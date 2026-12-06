"""Application Profile loader. The orchestrator calls this once per run."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

from .models import ApplicationContext


def load_yaml(path: str | Path) -> dict[str, Any]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected YAML mapping: {path}")
    return data


def _resolved(value: Any) -> str:
    if value is None:
        return ""
    return os.path.expandvars(str(value))


class ProfileService:
    def load(self, path: str | Path, manifest: dict[str, Any] | None = None) -> ApplicationContext:
        root = load_yaml(path)
        profile = root.get("application_profile")
        if not isinstance(profile, dict):
            raise ValueError("Profile YAML must contain application_profile mapping")
        for key in ("application_id", "application_name", "application_version"):
            if not profile.get(key):
                raise ValueError(f"Profile missing {key}")

        manifest = manifest or {}
        if manifest:
            if profile["application_id"] != manifest.get("application_id"):
                raise ValueError("Profile and manifest application_id mismatch")
            if profile["application_version"] != manifest.get("application_version"):
                raise ValueError("Profile and manifest application_version mismatch")

        rag_scope_id = str(manifest.get("rag_scope_id") or profile.get("rag_scope_id") or profile["application_id"].lower())
        collection_name = str(manifest.get("collection") or rag_scope_id)
        return ApplicationContext(
            application_id=str(profile["application_id"]),
            application_name=str(profile["application_name"]),
            application_version=str(profile["application_version"]),
            rag_scope_id=rag_scope_id,
            business_summary=_resolved(profile.get("business_purpose", "")),
            repository_reference=_resolved(profile.get("repository_reference", "")),
            sdd_reference=_resolved(profile.get("sdd_reference", "")),
            security_context=_resolved(profile.get("security_context", "")),
            deployment_context=_resolved(profile.get("deployment_context", "")),
            collection_name=collection_name,
        )
