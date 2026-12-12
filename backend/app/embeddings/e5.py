from __future__ import annotations

import logging
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)


class E5Embedder:
    """Multilingual E5 embeddings via sentence-transformers (lazy import).

    E5 requires asymmetric prefixes: ``query:`` for questions and
    ``passage:`` for indexed chunks.
    """

    def __init__(
        self,
        model_name: str = "intfloat/multilingual-e5-large",
        *,
        device: str | None = None,
        batch_size: int = 32,
        expected_dim: int | None = None,
    ):
        try:
            from sentence_transformers import SentenceTransformer  # type: ignore
        except Exception as exc:  # pragma: no cover - optional runtime
            raise RuntimeError(
                "sentence-transformers is required for E5 embeddings. "
                "Install with: pip install '.[ml]'"
            ) from exc
        self.name = model_name
        self.batch_size = batch_size
        self._model: Any = SentenceTransformer(model_name, device=device)
        self.dim = int(self._model.get_sentence_embedding_dimension())
        if expected_dim and expected_dim != self.dim:
            raise ValueError(
                f"EMBEDDING_DIM={expected_dim} does not match {model_name} dimension {self.dim}. "
                "Update EMBEDDING_DIM (768 for e5-base, 1024 for e5-large)."
            )

    def _encode(self, texts: list[str], prefix: str) -> list[list[float]]:
        if not texts:
            return []
        prepared = [f"{prefix}{text}" for text in texts]
        vectors = self._model.encode(
            prepared,
            batch_size=self.batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
            convert_to_numpy=True,
        )
        return np.asarray(vectors, dtype=np.float32).tolist()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._encode(texts, "passage: ")

    def embed_query(self, text: str) -> list[float]:
        vectors = self._encode([text], "query: ")
        return vectors[0] if vectors else []
