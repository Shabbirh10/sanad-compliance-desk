from __future__ import annotations

import hashlib

import numpy as np

from app.core.text import tokenize


class HashingEmbedder:
    """Deterministic, dependency-free multilingual feature hashing embedder.

    Used for tests, offline demos, and as an explicit fallback when the E5
    weights are unavailable. It combines word, word-bigram, and character
    n-gram features so Arabic and English share a stable vector space.
    """

    name = "hashing-multilingual"

    def __init__(self, dim: int = 1024):
        if dim <= 0:
            raise ValueError("dim must be positive")
        self.dim = dim

    @staticmethod
    def _feature_index(feature: str) -> tuple[int, float]:
        digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
        value = int.from_bytes(digest, "big")
        index = value % 1024  # resolved below against dim
        sign = 1.0 if (value >> 63) & 1 == 0 else -1.0
        return index, sign

    def _vector(self, text: str) -> np.ndarray:
        vector = np.zeros(self.dim, dtype=np.float32)
        tokens = tokenize(text, remove_stopwords=False)
        if not tokens:
            return vector
        features: list[tuple[str, float]] = []
        for token in tokens:
            features.append((f"w:{token}", 1.0))
            normalized = token.replace(" ", "")
            for size in (3, 4, 5):
                if len(normalized) >= size:
                    for start in range(len(normalized) - size + 1):
                        features.append((f"c{size}:{normalized[start:start + size]}", 0.22))
        for first, second in zip(tokens, tokens[1:]):
            features.append((f"b:{first}:{second}", 0.45))
        for feature, weight in features:
            digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
            value = int.from_bytes(digest, "big")
            index = value % self.dim
            sign = 1.0 if (value >> 63) & 1 == 0 else -1.0
            vector[index] += sign * weight
        norm = float(np.linalg.norm(vector))
        if norm > 0:
            vector /= norm
        return vector

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(text).tolist() for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text).tolist()
