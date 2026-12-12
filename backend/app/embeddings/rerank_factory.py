from __future__ import annotations

import logging

from app.config import Settings
from app.embeddings.rerank import CrossEncoderReranker, HeuristicReranker, Reranker

logger = logging.getLogger(__name__)


def _cross_encoder_available() -> bool:
    try:
        import sentence_transformers  # noqa: F401

        return True
    except Exception:
        return False


def create_reranker(settings: Settings) -> Reranker:
    if settings.reranker_provider == "heuristic":
        return HeuristicReranker()
    if settings.reranker_provider == "cross-encoder":
        return CrossEncoderReranker(settings.reranker_model, device=settings.embedding_device)
    if _cross_encoder_available():
        try:
            return CrossEncoderReranker(settings.reranker_model, device=settings.embedding_device)
        except Exception as exc:  # pragma: no cover - depends on weights
            logger.warning("Cross-encoder unavailable (%s); using heuristic reranker", exc)
    else:
        logger.info("sentence-transformers not installed; using heuristic reranker")
    return HeuristicReranker()
