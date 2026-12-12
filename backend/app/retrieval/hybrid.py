from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

from app.config import Settings
from app.core.language import detect_language
from app.db.base import Store
from app.embeddings.base import Embedder
from app.embeddings.rerank import Reranker
from app.retrieval.rrf import reciprocal_rank_fusion

logger = logging.getLogger(__name__)


@dataclass
class HybridSearchResult:
    results: list[dict[str, Any]] = field(default_factory=list)
    trace: dict[str, Any] = field(default_factory=dict)


def _stage_summary(results: list[tuple[dict[str, Any], float]], limit: int = 12) -> list[dict[str, Any]]:
    return [
        {"chunk_id": chunk["id"], "rank": rank, "score": round(float(score), 6)}
        for rank, (chunk, score) in enumerate(results[:limit], start=1)
    ]


class HybridSearcher:
    """Dense + lexical retrieval with RRF fusion and cross-encoder reranking."""

    def __init__(
        self,
        store: Store,
        embedder: Embedder,
        reranker: Reranker,
        settings: Settings,
    ):
        self.store = store
        self.embedder = embedder
        self.reranker = reranker
        self.settings = settings

    def search(
        self,
        query: str,
        *,
        doc_ids: list[str] | None = None,
        top_k: int | None = None,
        final_k: int | None = None,
    ) -> HybridSearchResult:
        query = (query or "").strip()
        if not query:
            raise ValueError("Search query must not be empty")
        if doc_ids is not None and not doc_ids:
            return HybridSearchResult(
                results=[],
                trace={
                    "query": query,
                    "language": detect_language(query),
                    "counts": {"dense": 0, "lexical": 0, "fused": 0, "final": 0},
                    "note": "empty document filter",
                },
            )

        top_k = top_k or self.settings.retrieval_top_k
        final_k = final_k or self.settings.retrieval_final_k
        final_k = max(1, min(final_k, top_k))
        trace: dict[str, Any] = {
            "query": query,
            "language": detect_language(query),
            "doc_ids": doc_ids,
            "top_k": top_k,
            "final_k": final_k,
            "rrf_k": self.settings.rrf_k,
            "embedder": self.embedder.name,
            "reranker": self.reranker.name,
            "timings_ms": {},
            "counts": {},
        }

        started = time.perf_counter()
        query_vector = self.embedder.embed_query(query)
        dense_results = self.store.dense_search(query_vector, doc_ids, top_k)
        trace["timings_ms"]["dense"] = round((time.perf_counter() - started) * 1000, 2)

        started = time.perf_counter()
        try:
            lexical_results = self.store.lexical_search(query, doc_ids, top_k)
        except Exception as exc:  # pragma: no cover - backend specific
            logger.warning("Lexical retrieval failed: %s", exc)
            trace["lexical_error"] = str(exc)
            lexical_results = []
        trace["timings_ms"]["lexical"] = round((time.perf_counter() - started) * 1000, 2)

        started = time.perf_counter()
        fused = reciprocal_rank_fusion(
            [("dense", dense_results), ("lexical", lexical_results)], k=self.settings.rrf_k
        )
        trace["timings_ms"]["fuse"] = round((time.perf_counter() - started) * 1000, 2)

        started = time.perf_counter()
        reranked = self.reranker.rerank(query, fused, final_k) if fused else []
        trace["timings_ms"]["rerank"] = round((time.perf_counter() - started) * 1000, 2)
        for result in reranked:
            result["retrieval_language"] = detect_language(result.get("text") or "")

        trace["dense"] = _stage_summary(dense_results)
        trace["lexical"] = _stage_summary(lexical_results)
        trace["fused"] = _stage_summary([(item, item["fused_score"]) for item in fused])
        trace["reranked"] = _stage_summary([(item, item.get("score") or 0.0) for item in reranked])
        trace["counts"] = {
            "dense": len(dense_results),
            "lexical": len(lexical_results),
            "fused": len(fused),
            "final": len(reranked),
        }
        trace["total_ms"] = round(
            sum(value for key, value in trace["timings_ms"].items() if key != "total"), 2
        )
        return HybridSearchResult(results=reranked, trace=trace)
