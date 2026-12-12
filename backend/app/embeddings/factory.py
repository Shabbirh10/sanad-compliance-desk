from __future__ import annotations

import logging

from app.config import Settings
from app.embeddings.base import Embedder
from app.embeddings.e5 import E5Embedder
from app.embeddings.hashing import HashingEmbedder

logger = logging.getLogger(__name__)


def _sentence_transformers_available() -> bool:
    try:
        import sentence_transformers  # noqa: F401

        return True
    except Exception:
        return False


def create_embedder(settings: Settings) -> Embedder:
    dim = settings.resolved_embedding_dim
    provider = settings.embedding_provider
    if provider == "hashing":
        logger.info("Using deterministic hashing embedder (dim=%s)", dim)
        return HashingEmbedder(dim)
    if provider == "e5":
        return E5Embedder(
            settings.embedding_model,
            device=settings.embedding_device,
            batch_size=settings.embedding_batch_size,
            expected_dim=dim,
        )
    if _sentence_transformers_available():
        try:
            return E5Embedder(
                settings.embedding_model,
                device=settings.embedding_device,
                batch_size=settings.embedding_batch_size,
                expected_dim=dim,
            )
        except Exception as exc:  # pragma: no cover - depends on weights
            logger.warning("E5 unavailable (%s); falling back to hashing embedder", exc)
    else:
        logger.info("sentence-transformers not installed; using hashing embedder")
    return HashingEmbedder(dim)
