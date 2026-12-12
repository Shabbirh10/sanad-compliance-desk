from __future__ import annotations

import json
import math
import re
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from app.core.text import tokenize

_JSON_FIELDS = ("bbox", "anchors", "table_data", "doc_metadata", "findings", "citations", "retrieval_trace", "token_usage")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _loads(value: Any, default: Any) -> Any:
    if value is None or value == "":
        return default
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


def row_to_document(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    data = dict(row)
    data["doc_metadata"] = _loads(data.get("doc_metadata"), {})
    return data


def row_to_chunk(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    data = dict(row)
    for field in ("bbox", "anchors", "table_data"):
        if field in data:
            data[field] = _loads(data[field], [] if field != "table_data" else None)
    if "is_table" in data:
        data["is_table"] = bool(data["is_table"])
    data.pop("embedding_json", None)
    return data


class SQLiteStore:
    """Portable store with in-process cosine retrieval and BM25.

    PostgreSQL + pgvector is used in production; this backend keeps local
    development and the entire test suite network- and service-free.
    """

    backend = "sqlite"

    def __init__(self, path: str | Path, embedding_dim: int = 1024):
        self.path = str(Path(path).expanduser().resolve())
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.embedding_dim = embedding_dim
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False, timeout=30)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._cache: list[dict[str, Any]] | None = None
        self._cache_vectors: np.ndarray | None = None
        self._init_schema()

    # ------------------------------------------------------------------ schema
    def _init_schema(self) -> None:
        with self._lock, self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL,
                    content_type TEXT,
                    sha256 TEXT NOT NULL UNIQUE,
                    language TEXT NOT NULL DEFAULT 'en',
                    page_count INTEGER NOT NULL DEFAULT 0,
                    chunk_count INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'ingested',
                    storage_path TEXT,
                    doc_metadata TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS chunks (
                    id TEXT PRIMARY KEY,
                    doc_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    ordinal INTEGER NOT NULL,
                    page INTEGER NOT NULL,
                    section TEXT,
                    clause TEXT,
                    text TEXT NOT NULL,
                    normalized_text TEXT NOT NULL,
                    language TEXT NOT NULL DEFAULT 'en',
                    token_count INTEGER NOT NULL DEFAULT 0,
                    bbox TEXT,
                    anchors TEXT NOT NULL DEFAULT '[]',
                    is_table INTEGER NOT NULL DEFAULT 0,
                    table_data TEXT,
                    embedding_json TEXT NOT NULL,
                    doc_metadata TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(doc_id, ordinal);
                CREATE INDEX IF NOT EXISTS idx_chunks_page ON chunks(doc_id, page);
                CREATE INDEX IF NOT EXISTS idx_chunks_language ON chunks(language);
                CREATE TABLE IF NOT EXISTS evaluations (
                    id TEXT PRIMARY KEY,
                    thread_id TEXT NOT NULL,
                    query TEXT NOT NULL,
                    language TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    findings TEXT NOT NULL DEFAULT '[]',
                    citations TEXT NOT NULL DEFAULT '[]',
                    retrieval_trace TEXT NOT NULL DEFAULT '{}',
                    token_usage TEXT NOT NULL DEFAULT '{}',
                    latency_ms INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_evaluations_created ON evaluations(created_at DESC);
                """
            )

    # --------------------------------------------------------------- documents
    def create_document(self, document: dict[str, Any]) -> None:
        payload = dict(document)
        payload.setdefault("id", str(uuid.uuid4()))
        payload.setdefault("created_at", utc_now())
        payload.setdefault("doc_metadata", {})
        if not isinstance(payload["doc_metadata"], str):
            payload["doc_metadata"] = json.dumps(payload["doc_metadata"], ensure_ascii=False)
        columns = [
            "id", "filename", "content_type", "sha256", "language", "page_count",
            "chunk_count", "status", "storage_path", "doc_metadata", "created_at",
        ]
        placeholders = ",".join("?" for _ in columns)
        with self._lock, self._conn:
            self._conn.execute(
                f"INSERT INTO documents ({','.join(columns)}) VALUES ({placeholders})",
                [payload.get(column) for column in columns],
            )
        self._invalidate()

    def update_document(self, doc_id: str, fields: dict[str, Any]) -> None:
        if not fields:
            return
        allowed = {"language", "page_count", "chunk_count", "status", "storage_path", "doc_metadata"}
        payload = {key: value for key, value in fields.items() if key in allowed}
        if "doc_metadata" in payload and not isinstance(payload["doc_metadata"], str):
            payload["doc_metadata"] = json.dumps(payload["doc_metadata"], ensure_ascii=False)
        if not payload:
            return
        assignments = ",".join(f"{key}=?" for key in payload)
        with self._lock, self._conn:
            self._conn.execute(
                f"UPDATE documents SET {assignments} WHERE id=?", [*payload.values(), doc_id]
            )

    def find_document_by_sha(self, sha256: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM documents WHERE sha256=?", (sha256,)
            ).fetchone()
        return row_to_document(row) if row else None

    def get_document(self, doc_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
        return row_to_document(row) if row else None

    def list_documents(self, limit: int = 50, offset: int = 0) -> tuple[list[dict[str, Any]], int]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM documents ORDER BY created_at DESC LIMIT ? OFFSET ?", (limit, offset)
            ).fetchall()
            total = self._conn.execute("SELECT COUNT(*) AS n FROM documents").fetchone()["n"]
        return [row_to_document(row) for row in rows], int(total)

    def delete_document(self, doc_id: str) -> bool:
        with self._lock, self._conn:
            cursor = self._conn.execute("DELETE FROM documents WHERE id=?", (doc_id,))
        self._invalidate()
        return cursor.rowcount > 0

    # ------------------------------------------------------------------ chunks
    def insert_chunks(self, chunks: list[dict[str, Any]]) -> None:
        if not chunks:
            return
        columns = [
            "id", "doc_id", "ordinal", "page", "section", "clause", "text", "normalized_text",
            "language", "token_count", "bbox", "anchors", "is_table", "table_data",
            "embedding_json", "doc_metadata", "created_at",
        ]
        rows: list[list[Any]] = []
        for chunk in chunks:
            payload = dict(chunk)
            payload.setdefault("id", str(uuid.uuid4()))
            payload.setdefault("created_at", utc_now())
            payload.setdefault("doc_metadata", {})
            payload["bbox"] = json.dumps(payload.get("bbox"), ensure_ascii=False) if payload.get("bbox") else None
            payload["anchors"] = json.dumps(payload.get("anchors") or [], ensure_ascii=False)
            payload["table_data"] = (
                json.dumps(payload["table_data"], ensure_ascii=False) if payload.get("table_data") else None
            )
            payload["doc_metadata"] = json.dumps(payload.get("doc_metadata") or {}, ensure_ascii=False)
            payload["is_table"] = 1 if payload.get("is_table") else 0
            rows.append([payload.get(column) for column in columns])
        placeholders = ",".join("?" for _ in columns)
        with self._lock, self._conn:
            self._conn.executemany(
                f"INSERT INTO chunks ({','.join(columns)}) VALUES ({placeholders})", rows
            )
        self._invalidate()

    def _chunk_query(self) -> str:
        return (
            "SELECT c.*, d.filename AS doc_filename FROM chunks c "
            "JOIN documents d ON d.id = c.doc_id"
        )

    def get_chunks(self, doc_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                self._chunk_query() + " WHERE c.doc_id=? ORDER BY c.ordinal", (doc_id,)
            ).fetchall()
        return [row_to_chunk(row) for row in rows]

    def get_chunk(self, chunk_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                self._chunk_query() + " WHERE c.id=?", (chunk_id,)
            ).fetchone()
        return row_to_chunk(row) if row else None

    def list_chunks(self, doc_ids: list[str] | None = None, limit: int | None = None) -> list[dict[str, Any]]:
        sql = self._chunk_query()
        params: list[Any] = []
        if doc_ids:
            sql += f" WHERE c.doc_id IN ({','.join('?' for _ in doc_ids)})"
            params.extend(doc_ids)
        sql += " ORDER BY c.doc_id, c.ordinal"
        if limit:
            sql += " LIMIT ?"
            params.append(limit)
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [row_to_chunk(row) for row in rows]

    def _load_search_cache(self) -> list[dict[str, Any]]:
        if self._cache is not None:
            return self._cache
        with self._lock:
            rows = self._conn.execute(
                self._chunk_query() + " ORDER BY c.doc_id, c.ordinal"
            ).fetchall()
        cached: list[dict[str, Any]] = []
        vectors: list[list[float]] = []
        for row in rows:
            data = dict(row)
            embedding = _loads(data.pop("embedding_json", "[]"), [])
            for field in ("bbox", "anchors", "table_data"):
                data[field] = _loads(data.get(field), [] if field != "table_data" else None)
            data["is_table"] = bool(data.get("is_table"))
            data["_embedding"] = np.asarray(embedding, dtype=np.float32)
            data["_tokens"] = tokenize(data.get("normalized_text") or data.get("text") or "")
            cached.append(data)
            vectors.append(embedding)
        self._cache = cached
        if vectors and all(vectors):
            matrix = np.asarray(vectors, dtype=np.float32)
            norms = np.linalg.norm(matrix, axis=1, keepdims=True)
            self._cache_vectors = matrix / np.clip(norms, 1e-12, None)
        else:
            self._cache_vectors = None
        return cached

    def _invalidate(self) -> None:
        self._cache = None
        self._cache_vectors = None

    # ------------------------------------------------------------------ search
    def dense_search(
        self, query_vector: list[float], doc_ids: list[str] | None, limit: int
    ) -> list[tuple[dict[str, Any], float]]:
        rows = self._load_search_cache()
        if not rows or not query_vector:
            return []
        filtered_indices = [
            index for index, row in enumerate(rows) if not doc_ids or row["doc_id"] in set(doc_ids)
        ]
        if not filtered_indices:
            return []
        if self._cache_vectors is None:
            return []
        dim = self._cache_vectors.shape[1]
        if len(query_vector) != dim:
            raise ValueError(
                f"Query embedding dimension {len(query_vector)} does not match index dimension {dim}. "
                "Re-ingest after changing EMBEDDING_MODEL or clear the data directory."
            )
        query = np.asarray(query_vector, dtype=np.float32)
        query = query / max(float(np.linalg.norm(query)), 1e-12)
        scores = self._cache_vectors[filtered_indices] @ query
        order = np.argsort(-scores)[:limit]
        results: list[tuple[dict[str, Any], float]] = []
        for position in order:
            index = filtered_indices[int(position)]
            chunk = {key: value for key, value in rows[index].items() if not key.startswith("_")}
            results.append((chunk, round(float(scores[int(position)]), 6)))
        return results

    def lexical_search(
        self, query: str, doc_ids: list[str] | None, limit: int
    ) -> list[tuple[dict[str, Any], float]]:
        query_tokens = tokenize(query)
        if not query_tokens:
            return []
        rows = self._load_search_cache()
        if doc_ids:
            doc_id_set = set(doc_ids)
            rows = [row for row in rows if row["doc_id"] in doc_id_set]
        if not rows:
            return []
        k1, b = 1.5, 0.75
        documents_tokens = [row["_tokens"] for row in rows]
        avgdl = sum(len(tokens) for tokens in documents_tokens) / max(len(rows), 1)
        dfs: dict[str, int] = {}
        for tokens in documents_tokens:
            for token in set(tokens):
                if token in query_tokens:
                    dfs[token] = dfs.get(token, 0) + 1
        n_docs = len(rows)
        idf = {
            token: math.log(1 + (n_docs - df + 0.5) / (df + 0.5)) for token, df in dfs.items()
        }
        scored: list[tuple[dict[str, Any], float]] = []
        query_set = set(query_tokens)
        for row, tokens in zip(rows, documents_tokens):
            if not tokens:
                continue
            tf: dict[str, int] = {}
            for token in tokens:
                if token in query_set:
                    tf[token] = tf.get(token, 0) + 1
            if not tf:
                continue
            score = 0.0
            dl = len(tokens)
            for token, freq in tf.items():
                denominator = freq + k1 * (1 - b + b * dl / max(avgdl, 1e-9))
                score += idf.get(token, 0.0) * (freq * (k1 + 1)) / max(denominator, 1e-9)
            chunk = {key: value for key, value in row.items() if not key.startswith("_")}
            scored.append((chunk, round(score, 6)))
        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[:limit]

    # -------------------------------------------------------------- evaluations
    def save_evaluation(self, evaluation: dict[str, Any]) -> None:
        payload = dict(evaluation)
        payload.setdefault("id", str(uuid.uuid4()))
        payload.setdefault("created_at", utc_now())
        for field in ("findings", "citations", "retrieval_trace", "token_usage"):
            value = payload.get(field)
            if not isinstance(value, str):
                payload[field] = json.dumps(value or ([] if field in ("findings", "citations") else {}), ensure_ascii=False)
        columns = [
            "id", "thread_id", "query", "language", "summary", "findings", "citations",
            "retrieval_trace", "token_usage", "latency_ms", "created_at",
        ]
        with self._lock, self._conn:
            self._conn.execute(
                f"INSERT INTO evaluations ({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})",
                [payload.get(column) for column in columns],
            )

    def get_evaluation(self, evaluation_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM evaluations WHERE id=?", (evaluation_id,)
            ).fetchone()
        if not row:
            return None
        data = dict(row)
        for field in ("findings", "citations"):
            data[field] = _loads(data.get(field), [])
        for field in ("retrieval_trace", "token_usage"):
            data[field] = _loads(data.get(field), {})
        return data

    # ------------------------------------------------------------------- health
    def health(self) -> dict[str, Any]:
        try:
            with self._lock:
                documents = self._conn.execute("SELECT COUNT(*) AS n FROM documents").fetchone()["n"]
                chunks = self._conn.execute("SELECT COUNT(*) AS n FROM chunks").fetchone()["n"]
                evaluations = self._conn.execute("SELECT COUNT(*) AS n FROM evaluations").fetchone()["n"]
            return {
                "ok": True,
                "backend": "sqlite",
                "path": self.path,
                "documents": int(documents),
                "chunks": int(chunks),
                "evaluations": int(evaluations),
                "embedding_dim": self.embedding_dim,
                "vector_index": "in-process cosine",
            }
        except Exception as exc:
            return {"ok": False, "backend": "sqlite", "error": str(exc)}

    def close(self) -> None:
        with self._lock:
            self._conn.close()


def sqlite_path_from_url(url: str, fallback: Path) -> Path:
    if url.startswith("sqlite:///"):
        raw = url.replace("sqlite:///", "", 1)
        return Path(raw).expanduser()
    if url.startswith("sqlite://"):
        raw = url.replace("sqlite://", "", 1)
        return Path(raw).expanduser()
    return fallback
