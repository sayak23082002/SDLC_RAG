"""Production RAG evaluation pipeline: MRR@K, nDCG@K, Recall@K, Precision@K, and Policy Compliance."""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import yaml


def _load_eval_file(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    raw = p.read_text(encoding="utf-8-sig")
    if p.suffix.lower() in {".yaml", ".yml"}:
        return yaml.safe_load(raw)
    return json.loads(raw)


def _matches_target(chunk: dict[str, Any], target: dict[str, Any]) -> bool:
    if chunk.get("document_id") != target.get("document_id"):
        return False
    target_heading = (target.get("heading_path") or "").strip()
    if target_heading:
        chunk_heading = (chunk.get("heading_path") or "").strip()
        if not chunk_heading.lower().startswith(target_heading.lower()):
            return False
    target_chunk_id = (target.get("chunk_id") or "").strip()
    if target_chunk_id and chunk.get("chunk_id") != target_chunk_id:
        return False
    must_contain = target.get("must_contain") or []
    if must_contain:
        text_lower = (chunk.get("retrieved_text") or "").lower()
        if not all(token.lower() in text_lower for token in must_contain):
            return False
    return True


def _dcg(grades: list[int], k: int) -> float:
    score = 0.0
    for idx, grade in enumerate(grades[:k], start=1):
        if grade > 0:
            score += (float(2 ** grade - 1)) / math.log2(idx + 1)
    return score


def evaluate_rag_dataset(
    rag_service,
    application_context,
    dataset_path: str | Path,
    collection: str | None = None,
) -> dict[str, Any]:
    payload = _load_eval_file(dataset_path)
    default_top_k = int(payload.get("default_top_k", 5))
    cases = payload.get("test_cases") or []
    if not cases:
        raise ValueError(f"No test_cases found in evaluation dataset: {dataset_path}")

    case_reports: list[dict[str, Any]] = []
    by_agent: dict[str, list[dict[str, float]]] = {}

    for case in cases:
        test_id = case["test_id"]
        agent_id = case["agent_id"]
        query = case["query"]
        top_k = int(case.get("top_k", default_top_k))
        targets = case.get("expected_targets") or []
        relevant_targets = [t for t in targets if int(t.get("grade", 1)) > 0]
        if not relevant_targets:
            raise ValueError(f"Test case {test_id} must define at least one expected_target with grade > 0")

        retrieved = rag_service.retrieve(
            application_context=application_context,
            agent_id=agent_id,
            query=query,
            top_k=top_k,
            collection=collection,
        )

        # Match each retrieved chunk to the highest-graded matching target
        rank_grades: list[int] = []
        rank_binary_hits: list[int] = []
        matched_target_indices: set[int] = set()
        first_relevant_rank: int | None = None

        for rank_idx, chunk in enumerate(retrieved[:top_k], start=1):
            best_grade = 0
            best_t_idx: int | None = None
            for t_idx, target in enumerate(targets):
                if _matches_target(chunk, target):
                    g = int(target.get("grade", 1))
                    if g > best_grade:
                        best_grade = g
                        best_t_idx = t_idx
            if best_t_idx is not None and best_grade > 0:
                rank_binary_hits.append(1)
                if first_relevant_rank is None:
                    first_relevant_rank = rank_idx
                # Only award graded DCG gain once per unique ground-truth target to prevent duplicate-chunk inflation
                if best_t_idx not in matched_target_indices:
                    rank_grades.append(best_grade)
                    matched_target_indices.add(best_t_idx)
                else:
                    rank_grades.append(0)
            else:
                rank_binary_hits.append(0)
                rank_grades.append(0)

        rr = (1.0 / first_relevant_rank) if first_relevant_rank is not None else 0.0
        precision_at_k = sum(rank_binary_hits) / float(top_k)
        recall_at_k = len(matched_target_indices) / float(len(relevant_targets))

        ideal_grades = sorted([int(t.get("grade", 1)) for t in relevant_targets], reverse=True)
        actual_dcg = _dcg(rank_grades, top_k)
        ideal_dcg = _dcg(ideal_grades, top_k)
        ndcg_at_k = (actual_dcg / ideal_dcg) if ideal_dcg > 0 else 0.0

        priority_hits = sum(1 for item in retrieved[:top_k] if item.get("policy_priority"))
        priority_rate = (priority_hits / float(len(retrieved[:top_k]))) if retrieved else 0.0

        metrics = {
            "mrr": round(rr, 4),
            "ndcg_at_k": round(ndcg_at_k, 4),
            "recall_at_k": round(recall_at_k, 4),
            "precision_at_k": round(precision_at_k, 4),
            "policy_priority_rate": round(priority_rate, 4),
        }
        by_agent.setdefault(agent_id, []).append(metrics)

        case_reports.append(
            {
                "test_id": test_id,
                "agent_id": agent_id,
                "top_k": top_k,
                "query": query,
                **metrics,
                "retrieved_chunks": [
                    {
                        "chunk_id": item["chunk_id"],
                        "document_id": item["document_id"],
                        "heading_path": item["heading_path"],
                        "distance": round(item["distance"], 4),
                        "policy_priority": item["policy_priority"],
                    }
                    for item in retrieved[:top_k]
                ],
            }
        )

    def _avg(items: list[dict[str, float]], key: str) -> float:
        return round(sum(x[key] for x in items) / float(len(items)), 4) if items else 0.0

    all_metrics = [c for group in by_agent.values() for c in group]
    agent_summary = {
        agent: {
            "cases": len(items),
            "MRR": _avg(items, "mrr"),
            "nDCG@K": _avg(items, "ndcg_at_k"),
            "Recall@K": _avg(items, "recall_at_k"),
            "Precision@K": _avg(items, "precision_at_k"),
            "PolicyPriorityRate@K": _avg(items, "policy_priority_rate"),
        }
        for agent, items in sorted(by_agent.items())
    }

    return {
        "application_id": application_context.application_id,
        "rag_scope_id": application_context.rag_scope_id,
        "total_cases": len(case_reports),
        "overall_metrics": {
            "MRR": _avg(all_metrics, "mrr"),
            "nDCG@K": _avg(all_metrics, "ndcg_at_k"),
            "Recall@K": _avg(all_metrics, "recall_at_k"),
            "Precision@K": _avg(all_metrics, "precision_at_k"),
            "PolicyPriorityRate@K": _avg(all_metrics, "policy_priority_rate"),
        },
        "by_agent": agent_summary,
        "cases": case_reports,
    }

