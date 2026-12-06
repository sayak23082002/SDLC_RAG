from __future__ import annotations

import math
import re
from collections import defaultdict


def _matches(meta, where):
    if not where:
        return True
    if "$and" in where:
        return all(_matches(meta, clause) for clause in where["$and"])
    if "$or" in where:
        return any(_matches(meta, clause) for clause in where["$or"])
    for key, expected in where.items():
        actual = meta.get(key)
        if isinstance(expected, dict):
            if "$in" in expected and actual not in expected["$in"]:
                return False
            if "$nin" in expected and actual in expected["$nin"]:
                return False
            if "$ne" in expected and (actual is None or actual == expected["$ne"]):
                return False
            if "$eq" in expected and actual != expected["$eq"]:
                return False
        elif actual != expected:
            return False
    return True


def _doc_matches(document, where_document):
    """Chroma ``where_document``: $contains (case-sensitive substring), $and, $or."""
    if not where_document:
        return True
    if "$and" in where_document:
        return all(_doc_matches(document, c) for c in where_document["$and"])
    if "$or" in where_document:
        return any(_doc_matches(document, c) for c in where_document["$or"])
    if "$contains" in where_document:
        return where_document["$contains"] in document
    raise ValueError(f"unsupported where_document: {where_document}")


def _distance(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if not na or not nb:
        return 1.0
    return 1.0 - dot / (na * nb)


class FakeCollection:
    def __init__(self, name, metadata=None):
        self.name = name
        self.metadata = metadata or {}
        self.rows = {}

    def count(self):
        return len(self.rows)

    def upsert(self, ids, documents, embeddings, metadatas):
        for id_, doc, emb, meta in zip(ids, documents, embeddings, metadatas):
            self.rows[id_] = {"document": doc, "embedding": list(emb), "metadata": dict(meta)}

    def delete(self, ids=None, where=None):
        if ids is not None:
            for id_ in list(ids):
                self.rows.pop(id_, None)
            return
        if where is not None:
            for id_ in [key for key, row in self.rows.items() if _matches(row["metadata"], where)]:
                self.rows.pop(id_, None)

    def update(self, ids, metadatas=None, documents=None, embeddings=None):
        for index, id_ in enumerate(ids):
            if id_ not in self.rows:
                continue
            if metadatas is not None:
                self.rows[id_]["metadata"].update(metadatas[index])
            if documents is not None:
                self.rows[id_]["document"] = documents[index]
            if embeddings is not None:
                self.rows[id_]["embedding"] = list(embeddings[index])

    def get(self, ids=None, where=None, where_document=None, limit=None, offset=None, include=None):
        include = include or []
        items = [(id_, row) for id_, row in self.rows.items()
                 if (ids is None or id_ in ids)
                 and _matches(row["metadata"], where)
                 and _doc_matches(row["document"], where_document)]
        if offset:
            items = items[offset:]
        if limit is not None:
            items = items[:limit]
        result = {"ids": [id_ for id_, _ in items]}
        if "documents" in include:
            result["documents"] = [row["document"] for _, row in items]
        if "metadatas" in include:
            result["metadatas"] = [row["metadata"] for _, row in items]
        if "embeddings" in include:
            result["embeddings"] = [row["embedding"] for _, row in items]
        return result

    def query(self, query_embeddings, n_results, where=None, include=None):
        vector = query_embeddings[0]
        items = [(id_, row, _distance(vector, row["embedding"])) for id_, row in self.rows.items() if _matches(row["metadata"], where)]
        items.sort(key=lambda item: item[2])
        items = items[:n_results]
        return {
            "ids": [[item[0] for item in items]],
            "documents": [[item[1]["document"] for item in items]],
            "metadatas": [[item[1]["metadata"] for item in items]],
            "distances": [[item[2] for item in items]],
        }


class FakeClient:
    def __init__(self):
        self.collections = {}

    def get_or_create_collection(self, name, metadata=None):
        if name not in self.collections:
            self.collections[name] = FakeCollection(name, metadata)
        return self.collections[name]

    def get_collection(self, name):
        if name not in self.collections:
            raise ValueError(f"Collection {name} not found")
        return self.collections[name]

    def heartbeat(self):
        return 1

    def list_collections(self):
        return [self.collections[name] for name in sorted(self.collections)]

    def delete_collection(self, name):
        if name not in self.collections:
            raise ValueError(f"Collection {name} not found")
        del self.collections[name]


class FakeStore:
    def __init__(self):
        self.client = FakeClient()

    def collection(self, name, create=True, metadata=None):
        return self.client.get_or_create_collection(name, metadata) if create else self.client.get_collection(name)

    def list_scope_collections(self, base_collection):
        prefix = f"{base_collection}__"
        return sorted(n for n in self.client.collections if n == base_collection or n.startswith(prefix))


class DeterministicEmbedder:
    model = "mxbai-embed-large"
    dimension = 1024

    def embed(self, texts):
        vectors = []
        for text in texts:
            vector = [0.0] * self.dimension
            tokens = re.findall(r"[a-z0-9_]+", text.lower())
            if not tokens:
                tokens = ["empty"]
            for token in tokens:
                index = sum((i + 1) * ord(ch) for i, ch in enumerate(token)) % self.dimension
                vector[index] += 1.0
            vectors.append(vector)
        return vectors
