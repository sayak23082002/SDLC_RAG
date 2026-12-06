"""Knowledge Hub (SDLC M18): dynamic, run-scoped documents with hybrid retrieval.

This is the RAG-backed replacement of the SQLite-FTS5 Knowledge Hub described in the project plan.
It is deliberately separate from the curated manifest pipeline (``ingestion.py`` / ``runtime.py``):

* documents are pushed at run time through an API (no manifest / CSV rewrite, no pack validation);
* every row carries ``scope`` (``global`` | ``run``), ``run_id``, ``doc_type``, ``version``, ``status``;
* run isolation is enforced in the Chroma ``where`` filter *and* re-checked in Python;
* a per-agent hard allow-list is stored as scalar ``consumer_<agent>`` flags (same convention as the
  curated flow);
* retrieval is hybrid: dense (cosine) + lexical (exact-identifier ``$contains`` candidates + BM25),
  fused with Reciprocal Rank Fusion, so exact identifiers are never missed by the vector search;
* CP behaviour: any Chroma / embedding failure raises ``KnowledgeBackendError``. Nothing is swallowed.

Chroma is the single source of truth. Two collections per application:

``knowledge__<app>__chunks``  embedded chunks (searchable)
``knowledge__<app>__docs``    one ``doc`` row and N ``section`` rows per document version. Section rows hold
                              the full section text (so ``get_section`` / ``outline`` / ``rebuild`` never
                              depend on chunk reassembly). Their vectors are constant placeholders and they
                              are never vector-searched.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import threading
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import wraps
from typing import Any, Callable, Iterable

from .chunking import chunks as split_chunks
from .config import Settings
from .errors import KnowledgeBackendError, KnowledgeNotFoundError, KnowledgeValidationError
from .policy import consumer_metadata_key

ROW_CHUNK = "chunk"
ROW_DOC = "doc"
ROW_SECTION = "section"
SCOPE_GLOBAL = "global"
SCOPE_RUN = "run"
SCOPES = (SCOPE_GLOBAL, SCOPE_RUN)
STATUS_CURRENT = "current"
STATUS_OLD = "old"

RRF_K = 60
EXACT_BONUS = 0.02
MAX_IDENTIFIER_TERMS = 6
MAX_WORD_TERMS = 4
_BATCH = 500

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-]{0,127}$")
_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-]{0,31}$")
_AGENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]{0,63}$")
_APP_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]{0,62}$")
_DOCTYPE_RE = re.compile(r"^[a-z0-9][a-z0-9_\-]{0,63}$")
_SECTION_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{1,128}$")

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
_SECTION_MARKER = re.compile(r"^\s*<!--\s*section_id:\s*([A-Za-z0-9_\-]+)\s*-->\s*$")
_MARKER_LINES = re.compile(r"(?m)^[ \t]*<!--\s*section_id:[^>]*-->[ \t]*\r?\n?")

_WORD = re.compile(r"[A-Za-z0-9_]+(?:[-.#:/][A-Za-z0-9_]+)*")
_TOKEN = re.compile(r"[a-z0-9_]+")
_STOP = frozenset(
    "the and for are but not you all any can has have had was were with that this from they will would "
    "there their what which who whom when where why how into than then them these those its our out use "
    "used using also does did done just such only over under about after before between each other more "
    "most some very".split()
)


# --------------------------------------------------------------------------------------------------
# Section parsing (invariant: "".join(section.text for section in sections) == original text)
# --------------------------------------------------------------------------------------------------
@dataclass
class Section:
    index: int
    section_id: str
    heading_path: str
    level: int
    lines: list[str] = field(default_factory=list)
    explicit: bool = False

    @property
    def text(self) -> str:
        return "".join(self.lines)


def slugify(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return slug[:100] or "section"


def parse_sections(text: str) -> list[Section]:
    """Split markdown into sections addressable by ``section_id``.

    A section starts at an explicit ``<!-- section_id: x -->`` marker (a heading that directly follows the
    marker belongs to it) or at a heading (id = slug of the heading). Text before the first section is
    ``_preamble``. Headings inside fenced code blocks are ignored.
    """
    sections: list[Section] = []
    used: set[str] = set()
    carry: list[str] = []
    stack: list[str] = []
    path = "(root)"
    cur: Section | None = None
    awaiting = False
    in_fence = False
    fence_char = ""

    def close() -> None:
        nonlocal cur, carry
        if cur is None:
            return
        body = "".join(cur.lines)
        if not body.strip():
            if sections:
                sections[-1].lines.extend(cur.lines)
            else:
                carry.extend(cur.lines)
        else:
            cur.lines = carry + cur.lines
            carry = []
            base, n = cur.section_id, 2
            while cur.section_id in used:
                cur.section_id = f"{base}-{n}"
                n += 1
            used.add(cur.section_id)
            cur.index = len(sections)
            sections.append(cur)
        cur = None

    for line in text.splitlines(keepends=True):
        stripped = line.rstrip("\r\n")
        fence = _FENCE.match(stripped)
        if fence:
            ch = fence.group(1)[0]
            if not in_fence:
                in_fence, fence_char = True, ch
            elif ch == fence_char:
                in_fence = False
        marker = None if in_fence else _SECTION_MARKER.match(stripped)
        heading = None if (in_fence or marker) else _HEADING.match(stripped)

        if marker:
            close()
            cur = Section(0, marker.group(1), path, 0, [line], explicit=True)
            awaiting = True
        elif heading:
            level = len(heading.group(1))
            title = heading.group(2).strip()
            stack = stack[: level - 1]
            while len(stack) < level - 1:
                stack.append("(untitled)")
            stack.append(title)
            path = " > ".join(stack)
            if cur is not None and awaiting:
                cur.heading_path, cur.level = path, level
                cur.lines.append(line)
                awaiting = False
            else:
                close()
                cur = Section(0, slugify(title), path, level, [line])
        else:
            if cur is None:
                cur = Section(0, "_preamble", path, 0, [])
            cur.lines.append(line)
            if stripped.strip():
                awaiting = False
    close()
    if carry and sections:
        sections[-1].lines.extend(carry)
    if not sections:
        raise KnowledgeValidationError("markdown is empty")
    return sections


def chunk_section(section: Section, size: int, overlap: int) -> list[str]:
    """Chunk one section. Marker comments are removed from the searchable text."""
    out: list[str] = []
    for _heading, body in split_chunks(section.text, size, overlap):
        clean = _MARKER_LINES.sub("", body).strip()
        if clean:
            out.append(clean)
    return out


# --------------------------------------------------------------------------------------------------
# Lexical helpers
# --------------------------------------------------------------------------------------------------
def _is_identifier(token: str) -> bool:
    if any(c in token for c in "_-.#:/"):
        return True
    if any(c.isdigit() for c in token) and any(c.isalpha() for c in token):
        return True
    if token.isdigit():
        return len(token) >= 3
    if token.isalpha() and token.isupper() and len(token) >= 2:
        return True
    return bool(re.search(r"[a-z][A-Z]", token))


def query_terms(query: str) -> tuple[list[str], list[str]]:
    """Return ``(identifiers, words)``: identifiers keep their case, words are lower-cased."""
    identifiers: list[str] = []
    words: list[str] = []
    for token in _WORD.findall(query):
        if len(token) < 2:
            continue
        if _is_identifier(token):
            if token not in identifiers:
                identifiers.append(token)
        else:
            low = token.lower()
            if len(low) >= 3 and low not in _STOP and low not in words:
                words.append(low)
    words = sorted(words, key=lambda w: -len(w))[:MAX_WORD_TERMS]
    return identifiers[:MAX_IDENTIFIER_TERMS], words


def _variants(term: str, identifier: bool) -> list[str]:
    seen: list[str] = []
    forms = (term, term.lower(), term.upper()) if identifier else (term, term.capitalize())
    for form in forms:
        if form not in seen:
            seen.append(form)
    return seen


def _contains_filter(variants: list[str]) -> dict[str, Any]:
    clauses = [{"$contains": v} for v in variants]
    return clauses[0] if len(clauses) == 1 else {"$or": clauses}


def bm25_scores(identifiers: list[str], words: list[str], texts: list[str],
                k1: float = 1.5, b: float = 0.75) -> list[float]:
    """BM25 over a candidate pool. Identifiers match as whole substrings, words as whole tokens.

    Returns scores normalised to ``[0, 1]`` (max of the pool = 1).
    """
    n = len(texts)
    if n == 0 or not (identifiers or words):
        return [0.0] * n
    lowered = [t.lower() for t in texts]
    token_lists = [_TOKEN.findall(t) for t in lowered]
    counters = [Counter(tokens) for tokens in token_lists]
    avgdl = (sum(len(t) for t in token_lists) / n) or 1.0
    terms: list[tuple[bool, str]] = [(True, i.lower()) for i in identifiers] + [(False, w) for w in words]

    def tf(index: int, is_id: bool, term: str) -> int:
        return lowered[index].count(term) if is_id else counters[index].get(term, 0)

    scores = [0.0] * n
    for is_id, term in terms:
        tfs = [tf(i, is_id, term) for i in range(n)]
        df = sum(1 for x in tfs if x > 0)
        if df == 0:
            continue
        idf = math.log(1.0 + (n - df + 0.5) / (df + 0.5))
        for i, f in enumerate(tfs):
            if f:
                dl = len(token_lists[i]) or 1
                scores[i] += idf * (f * (k1 + 1)) / (f + k1 * (1 - b + b * dl / avgdl))
    top = max(scores)
    return [s / top for s in scores] if top > 0 else scores


# --------------------------------------------------------------------------------------------------
# Service
# --------------------------------------------------------------------------------------------------
_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


def _lock_for(key: str) -> threading.RLock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.RLock())


def _guard(fn: Callable) -> Callable:
    """Turn any unexpected backend failure into ``KnowledgeBackendError`` (CP: never swallow)."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (KnowledgeValidationError, KnowledgeNotFoundError, KnowledgeBackendError):
            raise
        except Exception as exc:  # noqa: BLE001 - deliberate: classify every backend failure
            raise KnowledgeBackendError(f"{fn.__name__} failed: {type(exc).__name__}: {exc}") from exc

    return wrapper


def _and(clauses: list[dict[str, Any]]) -> dict[str, Any] | None:
    clauses = [c for c in clauses if c]
    if not clauses:
        return None
    return clauses[0] if len(clauses) == 1 else {"$and": clauses}


def _batched(items: list, size: int = _BATCH) -> Iterable[list]:
    for i in range(0, len(items), size):
        yield items[i : i + size]


def _check(pattern: re.Pattern, value: str, label: str) -> str:
    if not isinstance(value, str) or not pattern.match(value):
        raise KnowledgeValidationError(f"invalid {label}: {value!r}")
    return value


class KnowledgeHubService:
    """Stateless façade over a vector store (``ChromaStore`` or a test double) and an embedder."""

    def __init__(self, store, embedder, settings: Settings | None = None):
        self.store = store
        self.embedder = embedder
        self.settings = settings or Settings.from_env()

    # ---- naming / collections -------------------------------------------------------------------
    @staticmethod
    def collection_names(application_id: str) -> tuple[str, str]:
        _check(_APP_RE, application_id, "application_id")
        slug = re.sub(r"[^a-z0-9]+", "_", application_id.lower()).strip("_")[:40]
        return f"knowledge__{slug}__chunks", f"knowledge__{slug}__docs"

    def _meta_header(self) -> dict[str, Any]:
        return {
            "embedding_model": getattr(self.embedder, "model", self.settings.embedding_model),
            "embedding_dimension": int(getattr(self.embedder, "dimension", self.settings.embedding_dimension)),
            "managed_by": "sel-sdlc-knowledge-hub",
            "hnsw:space": "cosine",
        }

    def _chunks(self, application_id: str):
        name, _ = self.collection_names(application_id)
        return self.store.collection(name, create=True, metadata=self._meta_header())

    def _docs(self, application_id: str):
        _, name = self.collection_names(application_id)
        return self.store.collection(name, create=True, metadata=self._meta_header())

    def _placeholder_vector(self) -> list[float]:
        dim = int(getattr(self.embedder, "dimension", self.settings.embedding_dimension))
        return [1.0] + [0.0] * (dim - 1)

    # ---- ids ------------------------------------------------------------------------------------
    @staticmethod
    def scope_key(scope: str, run_id: str) -> str:
        return SCOPE_GLOBAL if scope == SCOPE_GLOBAL else f"run:{run_id}"

    @classmethod
    def _base_id(cls, app: str, scope: str, run_id: str, doc_id: str, version: str) -> str:
        return f"{app}:{cls.scope_key(scope, run_id)}:{doc_id}:v{version}"

    # ---- validation -----------------------------------------------------------------------------
    @staticmethod
    def _validate_scope(scope: str, run_id: str | None) -> str:
        if scope not in SCOPES:
            raise KnowledgeValidationError(f"scope must be one of {SCOPES}")
        if scope == SCOPE_RUN:
            _check(_ID_RE, run_id or "", "run_id")
            return run_id  # type: ignore[return-value]
        return ""

    @staticmethod
    def _visibility(agent_id: str, run_id: str | None, scope: str) -> list[dict[str, Any]]:
        _check(_AGENT_RE, agent_id, "agent_id")
        clauses: list[dict[str, Any]] = [{consumer_metadata_key(agent_id): True}]
        if scope == SCOPE_GLOBAL:
            clauses.append({"scope": SCOPE_GLOBAL})
        elif scope == SCOPE_RUN:
            _check(_ID_RE, run_id or "", "run_id")
            clauses += [{"scope": SCOPE_RUN}, {"run_id": run_id}]
        elif scope == "all":
            if run_id:
                _check(_ID_RE, run_id, "run_id")
                clauses.append({"$or": [{"scope": SCOPE_GLOBAL},
                                        {"$and": [{"scope": SCOPE_RUN}, {"run_id": run_id}]}]})
            else:
                clauses.append({"scope": SCOPE_GLOBAL})  # no run context => never see any run's data
        else:
            raise KnowledgeValidationError("scope must be 'global', 'run' or 'all'")
        return clauses

    @staticmethod
    def _is_visible(meta: dict[str, Any], app: str, agent_id: str, run_id: str | None, scope: str) -> bool:
        """Python-side re-check of the Chroma filter (defence in depth)."""
        if meta.get("application_id") != app or meta.get(consumer_metadata_key(agent_id)) is not True:
            return False
        m_scope = meta.get("scope")
        if m_scope == SCOPE_RUN:
            return scope in ("run", "all") and bool(run_id) and meta.get("run_id") == run_id
        return m_scope == SCOPE_GLOBAL and scope in ("global", "all")

    def _filters(self, app, row_type, agent_id, run_id, scope, doc_type=None, version=None,
                 include_old=False, doc_ids=None, doc_id=None, section_id=None) -> dict[str, Any] | None:
        clauses = [{"application_id": app}, {"row_type": row_type}] + self._visibility(agent_id, run_id, scope)
        if doc_type:
            clauses.append({"doc_type": _check(_DOCTYPE_RE, doc_type, "doc_type")})
        if version:
            clauses.append({"version": _check(_VERSION_RE, version, "version")})
        elif not include_old:
            clauses.append({"status": STATUS_CURRENT})
        if doc_ids:
            clauses.append({"doc_id": {"$in": [_check(_ID_RE, d, "doc_id") for d in doc_ids]}})
        if doc_id:
            clauses.append({"doc_id": _check(_ID_RE, doc_id, "doc_id")})
        if section_id:
            clauses.append({"section_id": _check(_SECTION_ID_RE, section_id, "section_id")})
        return _and(clauses)

    # ---- ingestion ------------------------------------------------------------------------------
    @_guard
    def ingest(self, application_id: str, doc_id: str, markdown: str, *, scope: str = SCOPE_GLOBAL,
               run_id: str | None = None, doc_type: str = "document", title: str | None = None,
               version: str = "1", source_path: str = "", allowed_agents: list[str],
               mark_previous_old: bool = True, chunk_size: int | None = None,
               return_chunks: bool = False,
               _force: bool = False, _status: str = STATUS_CURRENT) -> dict[str, Any]:
        _check(_APP_RE, application_id, "application_id")
        _check(_ID_RE, doc_id, "doc_id")
        _check(_VERSION_RE, version, "version")
        _check(_DOCTYPE_RE, doc_type, "doc_type")
        run_value = self._validate_scope(scope, run_id)
        if not isinstance(markdown, str) or not markdown.strip():
            raise KnowledgeValidationError("markdown must not be empty")
        agents = sorted({_check(_AGENT_RE, a, "allowed_agents item") for a in (allowed_agents or [])})
        if not agents:
            raise KnowledgeValidationError("allowed_agents must contain at least one agent")
        size = int(chunk_size or self.settings.chunk_size)
        if size < 200:
            raise KnowledgeValidationError("chunk_size must be >= 200 characters")
        overlap = min(int(self.settings.chunk_overlap), size // 4)
        title = (title or doc_id).strip() or doc_id

        with _lock_for(application_id):
            out = self._ingest_locked(application_id, doc_id, markdown, scope, run_value, doc_type, title,
                                      version, source_path, agents, mark_previous_old, size, overlap,
                                      _force, _status)
        if not return_chunks:
            out.pop("chunk_records", None)
        return out

    def _ingest_locked(self, app, doc_id, markdown, scope, run_value, doc_type, title, version, source_path,
                       agents, mark_previous_old, size, overlap, force, status) -> dict[str, Any]:
        chunks_col, docs_col = self._chunks(app), self._docs(app)
        base = self._base_id(app, scope, run_value, doc_id, version)
        doc_row_id = f"{base}:doc"
        checksum = hashlib.sha256(markdown.encode("utf-8")).hexdigest()
        meta_digest = hashlib.sha256(json.dumps(
            {"t": title, "d": doc_type, "a": agents, "s": source_path, "z": size}, sort_keys=True
        ).encode()).hexdigest()

        existing_doc = docs_col.get(ids=[doc_row_id], include=["metadatas"])
        existing_meta = (existing_doc.get("metadatas") or [None])[0] if existing_doc.get("ids") else None
        if (not force and existing_meta and existing_meta.get("checksum") == checksum
                and existing_meta.get("meta_digest") == meta_digest):
            return {"doc_id": doc_id, "version": version, "scope": scope, "run_id": run_value,
                    "status": "unchanged", "checksum": checksum,
                    "sections": int(existing_meta.get("section_count", 0)),
                    "chunks": int(existing_meta.get("chunk_count", 0)),
                    "replaced_chunks": 0, "marked_old_chunks": 0, "chunk_records": []}

        sections = parse_sections(markdown)
        chunk_ids: list[str] = []
        chunk_texts: list[str] = []
        chunk_inputs: list[str] = []
        chunk_metas: list[dict[str, Any]] = []
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        flags = {consumer_metadata_key(a): True for a in agents}
        common = {
            "application_id": app, "scope": scope, "run_id": run_value, "doc_id": doc_id, "doc_type": doc_type,
            "title": title, "version": version, "status": status, "checksum": checksum,
            "source_path": source_path, "ingested_at": now, "consumer_agents": json.dumps(agents), **flags,
        }
        index = 0
        for section in sections:
            for body in chunk_section(section, size, overlap):
                cid = f"{base}:c{index:04d}"
                chunk_ids.append(cid)
                chunk_texts.append(body)
                chunk_inputs.append(
                    f"Title: {title} | Type: {doc_type} | Section: {section.heading_path}\n\n{body}")
                chunk_metas.append({**common, "row_type": ROW_CHUNK, "chunk_id": cid, "chunk_index": index,
                                    "section_id": section.section_id, "section_index": section.index,
                                    "heading_path": section.heading_path})
                index += 1
        if not chunk_ids:
            raise KnowledgeValidationError("document produced no searchable chunks")

        vectors = self.embedder.embed(chunk_inputs)
        if len(vectors) != len(chunk_ids):
            raise KnowledgeBackendError("embedding count mismatch")

        # 1) upsert new chunks BEFORE deleting stale ones: the document is never left empty on failure
        for ids, docs, vecs, metas in zip(_batched(chunk_ids), _batched(chunk_texts), _batched(vectors),
                                          _batched(chunk_metas)):
            chunks_col.upsert(ids=ids, documents=docs, embeddings=vecs, metadatas=metas)
        old = chunks_col.get(where=_and([{"application_id": app}, {"doc_id": doc_id}, {"scope": scope},
                                         {"run_id": run_value}, {"version": version}]), include=[])
        stale = [i for i in (old.get("ids") or []) if i not in set(chunk_ids)]
        for batch in _batched(stale):
            chunks_col.delete(ids=batch)

        # 2) sections (full text) and 3) the doc row last: the doc row is the commit marker
        placeholder = self._placeholder_vector()
        sec_ids = [f"{base}:sec:{s.section_id}" for s in sections]
        sec_metas = [{**common, "row_type": ROW_SECTION, "section_id": s.section_id, "section_index": s.index,
                      "heading_path": s.heading_path, "level": s.level, "char_count": len(s.text),
                      "explicit_id": s.explicit} for s in sections]
        for ids, docs, metas in zip(_batched(sec_ids), _batched([s.text for s in sections]),
                                    _batched(sec_metas)):
            docs_col.upsert(ids=ids, documents=docs, embeddings=[placeholder] * len(ids), metadatas=metas)
        old_sec = docs_col.get(where=_and([{"application_id": app}, {"row_type": ROW_SECTION},
                                           {"doc_id": doc_id}, {"scope": scope}, {"run_id": run_value},
                                           {"version": version}]), include=[])
        for batch in _batched([i for i in (old_sec.get("ids") or []) if i not in set(sec_ids)]):
            docs_col.delete(ids=batch)
        docs_col.upsert(
            ids=[doc_row_id], documents=[title], embeddings=[placeholder],
            metadatas=[{**common, "row_type": ROW_DOC, "section_count": len(sections),
                        "chunk_count": len(chunk_ids), "char_count": len(markdown), "meta_digest": meta_digest,
                        "chunk_size": size}])

        marked = self._mark_previous_old(app, chunks_col, docs_col, doc_id, scope, run_value, version) \
            if (mark_previous_old and status == STATUS_CURRENT) else 0
        return {"doc_id": doc_id, "version": version, "scope": scope, "run_id": run_value,
                "status": "updated" if existing_meta else "created", "checksum": checksum,
                "sections": len(sections), "chunks": len(chunk_ids), "replaced_chunks": len(stale),
                "marked_old_chunks": marked,
                "chunk_records": [{"chunk_id": m["chunk_id"], "chunk_index": m["chunk_index"],
                                   "section_id": m["section_id"], "heading_path": m["heading_path"],
                                   "text": t} for m, t in zip(chunk_metas, chunk_texts)]}

    def _mark_previous_old(self, app, chunks_col, docs_col, doc_id, scope, run_value, version) -> int:
        where = _and([{"application_id": app}, {"doc_id": doc_id}, {"scope": scope}, {"run_id": run_value},
                      {"version": {"$ne": version}}, {"status": STATUS_CURRENT}])
        marked = 0
        for col in (chunks_col, docs_col):
            ids = list((col.get(where=where, include=[]).get("ids")) or [])
            for batch in _batched(ids):
                col.update(ids=batch, metadatas=[{"status": STATUS_OLD}] * len(batch))
            if col is chunks_col:
                marked = len(ids)
        return marked

    # ---- deletion -------------------------------------------------------------------------------
    @_guard
    def delete_run(self, application_id: str, run_id: str) -> dict[str, Any]:
        _check(_ID_RE, run_id, "run_id")
        with _lock_for(application_id):
            where = _and([{"application_id": application_id}, {"scope": SCOPE_RUN}, {"run_id": run_id}])
            counts = {}
            for label, col in (("chunks", self._chunks(application_id)), ("docs", self._docs(application_id))):
                ids = list((col.get(where=where, include=[]).get("ids")) or [])
                for batch in _batched(ids):
                    col.delete(ids=batch)
                counts[label] = len(ids)
            return {"run_id": run_id, "deleted_chunks": counts["chunks"], "deleted_doc_rows": counts["docs"]}

    @_guard
    def delete_document(self, application_id: str, doc_id: str, *, scope: str = SCOPE_GLOBAL,
                        run_id: str | None = None, version: str | None = None) -> dict[str, Any]:
        _check(_ID_RE, doc_id, "doc_id")
        run_value = self._validate_scope(scope, run_id)
        clauses = [{"application_id": application_id}, {"doc_id": doc_id}, {"scope": scope},
                   {"run_id": run_value}]
        if version:
            clauses.append({"version": _check(_VERSION_RE, version, "version")})
        with _lock_for(application_id):
            counts = {}
            for label, col in (("chunks", self._chunks(application_id)), ("docs", self._docs(application_id))):
                ids = list((col.get(where=_and(clauses), include=[]).get("ids")) or [])
                for batch in _batched(ids):
                    col.delete(ids=batch)
                counts[label] = len(ids)
        if not counts["chunks"] and not counts["docs"]:
            raise KnowledgeNotFoundError(f"document {doc_id} not found")
        return {"doc_id": doc_id, "deleted_chunks": counts["chunks"], "deleted_doc_rows": counts["docs"]}

    # ---- registry reads -------------------------------------------------------------------------
    @_guard
    def list_docs(self, application_id: str, agent_id: str, *, run_id: str | None = None, scope: str = "all",
                  doc_type: str | None = None, include_old: bool = False, version: str | None = None,
                  limit: int = 100, offset: int = 0) -> dict[str, Any]:
        where = self._filters(application_id, ROW_DOC, agent_id, run_id, scope, doc_type=doc_type,
                              version=version, include_old=include_old)
        rows = self._docs(application_id).get(where=where, include=["metadatas"])
        items = []
        for meta in rows.get("metadatas") or []:
            if not self._is_visible(meta, application_id, agent_id, run_id, scope):
                continue
            items.append({
                "doc_id": meta["doc_id"], "title": meta.get("title", ""), "doc_type": meta.get("doc_type", ""),
                "scope": meta["scope"], "run_id": meta.get("run_id", ""), "version": meta["version"],
                "status": meta["status"], "checksum": meta.get("checksum", ""),
                "source_path": meta.get("source_path", ""), "sections": int(meta.get("section_count", 0)),
                "chunks": int(meta.get("chunk_count", 0)), "ingested_at": meta.get("ingested_at", ""),
            })
        items.sort(key=lambda d: (d["scope"], d["doc_id"], d["version"]))
        limit = max(1, min(int(limit), 500))
        offset = max(0, int(offset))
        return {"total": len(items), "offset": offset, "limit": limit, "documents": items[offset: offset + limit]}

    @_guard
    def outline(self, application_id: str, agent_id: str, doc_id: str, *, run_id: str | None = None,
                scope: str = "all", version: str | None = None) -> dict[str, Any]:
        where = self._filters(application_id, ROW_SECTION, agent_id, run_id, scope, version=version,
                              doc_id=doc_id)
        rows = self._docs(application_id).get(where=where, include=["metadatas"])
        metas = [m for m in (rows.get("metadatas") or [])
                 if self._is_visible(m, application_id, agent_id, run_id, scope)]
        if not metas:
            raise KnowledgeNotFoundError(f"document {doc_id} not found")
        metas = self._latest_version(metas)
        metas.sort(key=lambda m: int(m.get("section_index", 0)))
        first = metas[0]
        return {
            "doc_id": doc_id, "title": first.get("title", ""), "version": first["version"],
            "status": first["status"], "scope": first["scope"], "run_id": first.get("run_id", ""),
            "sections": [{"section_id": m["section_id"], "heading_path": m.get("heading_path", ""),
                          "level": int(m.get("level", 0)), "char_count": int(m.get("char_count", 0)),
                          "citation": f"[{doc_id}#{m['section_id']}]"} for m in metas],
        }

    @_guard
    def get_section(self, application_id: str, agent_id: str, doc_id: str, section_id: str, *,
                    run_id: str | None = None, scope: str = "all", version: str | None = None) -> dict[str, Any]:
        where = self._filters(application_id, ROW_SECTION, agent_id, run_id, scope, version=version,
                              doc_id=doc_id, section_id=section_id)
        rows = self._docs(application_id).get(where=where, include=["documents", "metadatas"])
        pairs = [(d, m) for d, m in zip(rows.get("documents") or [], rows.get("metadatas") or [])
                 if self._is_visible(m, application_id, agent_id, run_id, scope)]
        if not pairs:
            raise KnowledgeNotFoundError(f"section {doc_id}#{section_id} not found")
        best = self._latest_version([m for _, m in pairs])[0]
        text = next(d for d, m in pairs if m is best)
        return {"citation": f"[{doc_id}#{section_id}]", "doc_id": doc_id, "section_id": section_id,
                "title": best.get("title", ""), "heading_path": best.get("heading_path", ""),
                "version": best["version"], "status": best["status"], "scope": best["scope"],
                "run_id": best.get("run_id", ""), "text": text}

    @staticmethod
    def _latest_version(metas: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Keep the rows of one version: the current one if any, else the most recently ingested."""
        by_version: dict[str, list[dict[str, Any]]] = {}
        for m in metas:
            by_version.setdefault(m["version"], []).append(m)
        pick = sorted(by_version.items(),
                      key=lambda kv: (kv[1][0].get("status") == STATUS_CURRENT, kv[1][0].get("ingested_at", ""),
                                      kv[0]), reverse=True)[0][1]
        return pick

    # ---- search ---------------------------------------------------------------------------------
    @_guard
    def search(self, application_id: str, agent_id: str, query: str, *, run_id: str | None = None,
               top_k: int = 5, scope: str = "all", doc_type: str | None = None, version: str | None = None,
               include_old: bool = False, doc_ids: list[str] | None = None) -> dict[str, Any]:
        if not isinstance(query, str) or not query.strip():
            raise KnowledgeValidationError("query must not be blank")
        if not 1 <= int(top_k) <= 50:
            raise KnowledgeValidationError("top_k must be between 1 and 50")
        top_k = int(top_k)
        where = self._filters(application_id, ROW_CHUNK, agent_id, run_id, scope, doc_type=doc_type,
                              version=version, include_old=include_old, doc_ids=doc_ids)
        col = self._chunks(application_id)
        pool = max(top_k * self.settings.retrieval_candidate_multiplier, self.settings.retrieval_min_candidates)

        vector = self.embedder.embed([query])[0]
        dense = col.query(query_embeddings=[vector], n_results=pool, where=where,
                          include=["documents", "metadatas", "distances"])
        candidates: dict[str, dict[str, Any]] = {}
        dense_order: list[str] = []
        dropped = 0
        for cid, text, meta, dist in zip((dense.get("ids") or [[]])[0], (dense.get("documents") or [[]])[0],
                                         (dense.get("metadatas") or [[]])[0],
                                         (dense.get("distances") or [[]])[0]):
            dist = float(dist)
            if dist > self.settings.max_cosine_distance:
                dropped += 1
                continue
            candidates[cid] = {"text": text, "meta": meta, "distance": dist}
            dense_order.append(cid)

        identifiers, words = query_terms(query)
        lexical_found = 0
        for terms, is_id, cap in ((identifiers, True, pool * 4), (words, False, pool * 2)):
            if not terms:
                continue
            variants: list[str] = []
            for term in terms:
                for v in _variants(term, is_id):
                    if v not in variants:
                        variants.append(v)
            got = col.get(where=where, where_document=_contains_filter(variants), limit=cap,
                          include=["documents", "metadatas"])
            for cid, text, meta in zip(got.get("ids") or [], got.get("documents") or [],
                                       got.get("metadatas") or []):
                if cid not in candidates:
                    candidates[cid] = {"text": text, "meta": meta, "distance": None}
                    lexical_found += 1

        # defence in depth: drop anything the filter should already have excluded
        for cid in [c for c, v in candidates.items()
                    if not self._is_visible(v["meta"], application_id, agent_id, run_id, scope)]:
            candidates.pop(cid)
        dense_order = [c for c in dense_order if c in candidates]

        ids = list(candidates)
        lex = bm25_scores(identifiers, words,
                          [f"{candidates[c]['meta'].get('heading_path', '')}\n{candidates[c]['text']}"
                           for c in ids])
        lex_by_id = dict(zip(ids, lex))
        lexical_order = sorted((c for c in ids if lex_by_id[c] > 0), key=lambda c: (-lex_by_id[c], c))
        dense_rank = {c: r for r, c in enumerate(dense_order, 1)}
        lex_rank = {c: r for r, c in enumerate(lexical_order, 1)}

        ident_low = [i.lower() for i in identifiers]
        max_score = 2.0 / (RRF_K + 1) + EXACT_BONUS
        ranked = []
        for cid in ids:
            c = candidates[cid]
            exact = any(i in c["text"].lower() or i in c["meta"].get("heading_path", "").lower()
                        for i in ident_low)
            score = ((1.0 / (RRF_K + dense_rank[cid]) if cid in dense_rank else 0.0)
                     + (1.0 / (RRF_K + lex_rank[cid]) if cid in lex_rank else 0.0)
                     + (EXACT_BONUS if exact else 0.0))
            ranked.append((score, exact, cid))
        ranked.sort(key=lambda t: (-t[0], candidates[t[2]]["distance"] if candidates[t[2]]["distance"] is not None
                                   else 9.0, t[2]))

        results = []
        for score, exact, cid in ranked[:top_k]:
            c = candidates[cid]
            m = c["meta"]
            results.append({
                "citation": f"[{m['doc_id']}#{m.get('section_id', '')}]", "chunk_id": cid,
                "doc_id": m["doc_id"], "title": m.get("title", ""), "doc_type": m.get("doc_type", ""),
                "scope": m["scope"], "run_id": m.get("run_id", ""), "version": m["version"],
                "status": m["status"], "section_id": m.get("section_id", ""),
                "section_index": int(m.get("section_index", 0)), "heading_path": m.get("heading_path", ""),
                "chunk_index": int(m.get("chunk_index", 0)), "text": c["text"],
                "score": round(min(1.0, score / max_score), 4),
                "distance": None if c["distance"] is None else round(c["distance"], 6),
                "lexical_score": round(lex_by_id[cid], 4), "exact_match": exact,
                "source_path": m.get("source_path", ""), "checksum": m.get("checksum", ""),
            })
        return {"count": len(results), "chunks": results,
                "diagnostics": {"dense_candidates": len(dense_order), "lexical_only_candidates": lexical_found,
                                "dense_dropped_by_cutoff": dropped, "identifiers": identifiers, "words": words}}

    # ---- maintenance ----------------------------------------------------------------------------
    @_guard
    def rebuild(self, application_id: str, confirm_application: str) -> dict[str, Any]:
        """Re-chunk and re-embed every stored document from its stored section text (deterministic ids)."""
        _check(_APP_RE, application_id, "application_id")
        if confirm_application != application_id:
            raise KnowledgeValidationError("rebuild requires confirm_application to equal application_id")
        with _lock_for(application_id):
            docs_col = self._docs(application_id)
            doc_rows = docs_col.get(where=_and([{"application_id": application_id}, {"row_type": ROW_DOC}]),
                                    include=["metadatas"])
            rebuilt, total_chunks = [], 0
            for meta in doc_rows.get("metadatas") or []:
                secs = docs_col.get(where=_and([
                    {"application_id": application_id}, {"row_type": ROW_SECTION}, {"doc_id": meta["doc_id"]},
                    {"scope": meta["scope"]}, {"run_id": meta["run_id"]}, {"version": meta["version"]}]),
                    include=["documents", "metadatas"])
                ordered = sorted(zip(secs.get("documents") or [], secs.get("metadatas") or []),
                                 key=lambda p: int(p[1].get("section_index", 0)))
                if not ordered:
                    raise KnowledgeBackendError(f"stored sections missing for {meta['doc_id']} v{meta['version']}")
                text = "".join(d for d, _ in ordered)
                size = int(meta.get("chunk_size") or self.settings.chunk_size)
                out = self._ingest_locked(
                    application_id, meta["doc_id"], text, meta["scope"], meta["run_id"], meta["doc_type"],
                    meta.get("title", meta["doc_id"]), meta["version"], meta.get("source_path", ""),
                    json.loads(meta["consumer_agents"]), False, size,
                    min(int(self.settings.chunk_overlap), size // 4), True, meta["status"])
                total_chunks += out["chunks"]
                rebuilt.append({"doc_id": meta["doc_id"], "version": meta["version"], "chunks": out["chunks"]})
            return {"documents": len(rebuilt), "chunks": total_chunks, "rebuilt": rebuilt}

    @_guard
    def health(self) -> dict[str, Any]:
        client = getattr(self.store, "client", None)
        heartbeat = getattr(client, "heartbeat", None)
        if callable(heartbeat):
            heartbeat()
        if client is not None and hasattr(client, "list_collections"):
            client.list_collections()
        vector = self.embedder.embed(["health check"])[0]
        expected = int(getattr(self.embedder, "dimension", self.settings.embedding_dimension))
        if len(vector) != expected:
            raise KnowledgeBackendError(f"embedding dimension {len(vector)} != expected {expected}")
        return {"status": "ok", "chroma": "ok",
                "embedding": {"model": getattr(self.embedder, "model", self.settings.embedding_model),
                              "dimension": len(vector)}}
