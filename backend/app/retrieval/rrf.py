from __future__ import annotations

from typing import Any


def reciprocal_rank_fusion(
    result_sets: list[tuple[str, list[tuple[dict[str, Any], float]]]],
    *,
    k: int = 60,
) -> list[dict[str, Any]]:
    """Fuse ranked result sets with RRF, preserving per-retriever provenance.

    ``result_sets`` is a list of ``(retriever_name, [(chunk, score), ...])``.
    """
    fused: dict[str, dict[str, Any]] = {}
    for retriever, results in result_sets:
        for rank, (chunk, score) in enumerate(results, start=1):
            chunk_id = chunk["id"]
            if chunk_id not in fused:
                enriched = dict(chunk)
                enriched["fused_score"] = 0.0
                enriched["scores"] = {}
                enriched["ranks"] = {}
                fused[chunk_id] = enriched
            item = fused[chunk_id]
            item["fused_score"] = round(item["fused_score"] + 1.0 / (k + rank), 8)
            item["ranks"][retriever] = rank
            item["scores"][retriever] = round(float(score), 6)
            if retriever == "dense":
                item["dense_score"] = round(float(score), 6)
            elif retriever == "lexical":
                item["lexical_score"] = round(float(score), 6)
    return sorted(fused.values(), key=lambda item: item["fused_score"], reverse=True)
