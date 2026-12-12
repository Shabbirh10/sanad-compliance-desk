from __future__ import annotations

import logging
import math
from typing import Any, Protocol, runtime_checkable

from app.core.citations import normalize_for_match
from app.core.text import keyword_tokens

logger = logging.getLogger(__name__)


@runtime_checkable
class Reranker(Protocol):
    name: str

    def rerank(self, query: str, candidates: list[dict[str, Any]], top_n: int) -> list[dict[str, Any]]: ...


class HeuristicReranker:
    """Offline reranker combining lexical coverage and dense similarity."""

    name = "heuristic-lexical-dense"

    def rerank(self, query: str, candidates: list[dict[str, Any]], top_n: int) -> list[dict[str, Any]]:
        terms = set(keyword_tokens(query, limit=32))
        normalized_query = normalize_for_match(query)
        scored: list[dict[str, Any]] = []
        for candidate in candidates:
            text = candidate.get("text") or ""
            normalized_text = normalize_for_match(text)
            token_set = set(keyword_tokens(text, limit=256))
            overlap = len(terms & token_set) / max(len(terms), 1) if terms else 0.0
            phrase = 1.0 if normalized_query and normalized_query in normalized_text else 0.0
            section_bonus = 0.0
            section = normalize_for_match(str(candidate.get("section") or ""))
            if terms and section and any(term in section for term in terms):
                section_bonus = 0.08
            dense = float(candidate.get("dense_score") or 0.0)
            dense_unit = max(0.0, min(1.0, (dense + 1.0) / 2.0))
            lexical = float(candidate.get("lexical_score") or 0.0)
            lexical_unit = lexical / (lexical + 1.0) if lexical > 0 else 0.0
            score = 0.5 * overlap + 0.18 * phrase + 0.16 * dense_unit + 0.16 * lexical_unit + section_bonus
            enriched = dict(candidate)
            enriched["rerank_score"] = round(score, 6)
            enriched["score"] = round(score, 6)
            scored.append(enriched)
        scored.sort(key=lambda item: (item.get("rerank_score") or 0.0, item.get("fused_score") or 0.0), reverse=True)
        return scored[:top_n]


class CrossEncoderReranker:
    """Multilingual cross-encoder reranker (lazy import)."""

    def __init__(self, model_name: str = "BAAI/bge-reranker-v2-m3", device: str | None = None):
        try:
            from sentence_transformers import CrossEncoder  # type: ignore
        except Exception as exc:  # pragma: no cover - optional runtime
            raise RuntimeError(
                "sentence-transformers is required for cross-encoder reranking. "
                "Install with: pip install '.[ml]'"
            ) from exc
        self.name = model_name
        self._model = CrossEncoder(model_name, device=device)

    def rerank(self, query: str, candidates: list[dict[str, Any]], top_n: int) -> list[dict[str, Any]]:
        if not candidates:
            return []
        pairs = [(query, candidate.get("text") or "") for candidate in candidates]
        try:
            scores = self._model.predict(pairs, show_progress_bar=False)
        except Exception as exc:  # pragma: no cover - runtime GPU issue
            logger.warning("Cross-encoder failed (%s); using heuristic fallback", exc)
            return HeuristicReranker().rerank(query, candidates, top_n)
        enriched: list[dict[str, Any]] = []
        for candidate, raw in zip(candidates, scores):
            score = 1.0 / (1.0 + math.exp(-float(raw)))
            item = dict(candidate)
            item["rerank_score"] = round(score, 6)
            item["score"] = round(score, 6)
            enriched.append(item)
        enriched.sort(key=lambda item: item["rerank_score"], reverse=True)
        return enriched[:top_n]
