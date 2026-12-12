from __future__ import annotations

import logging
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from app.core.text import tokenize

logger = logging.getLogger(__name__)

_CHUNK_COLUMNS = (
    "c.id, c.doc_id, c.ordinal, c.page, c.section, c.clause, c.text, c.normalized_text, "
    "c.language, c.token_count, c.bbox, c.anchors, c.is_table, c.table_data, c.doc_metadata, "
    "c.created_at, d.filename AS doc_filename"
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class PostgresStore:
    """PostgreSQL 16 + pgvector store with native dense and FTS ranking."""

    backend = "postgres"

    def __init__(self, dsn: str, embedding_dim: int = 1024):
        try:
            import psycopg  # noqa: F401
            from psycopg.types.json import Jsonb  # noqa: F401
        except Exception as exc:  # pragma: no cover - optional runtime
            raise RuntimeError(
                "psycopg is required for PostgreSQL. Install with: pip install 'psycopg[binary]'"
            ) from exc
        self.dsn = dsn.replace("postgresql+psycopg://", "postgresql://").replace("postgres://", "postgresql://")
        self.embedding_dim = embedding_dim
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[Any]:
        import psycopg
        from psycopg.rows import dict_row

        with psycopg.connect(self.dsn, row_factory=dict_row) as conn:
            yield conn

    def _init_schema(self) -> None:
        if not 64 <= self.embedding_dim <= 16384:
            raise ValueError("embedding_dim out of supported range")
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
                cur.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
                cur.execute(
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
                        doc_metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
                        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
                    )
                    """
                )
                cur.execute(
                    f"""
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
                        bbox JSONB,
                        anchors JSONB NOT NULL DEFAULT '[]'::jsonb,
                        is_table BOOLEAN NOT NULL DEFAULT false,
                        table_data JSONB,
                        embedding_vec vector({self.embedding_dim}) NOT NULL,
                        doc_metadata JSONB NOT NULL DEFAULT '{{}}'::jsonb,
                        search_tsv tsvector GENERATED ALWAYS AS (
                            to_tsvector('simple', coalesce(normalized_text, ''))
                        ) STORED,
                        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
                    )
                    """
                )
                cur.execute("CREATE INDEX IF NOT EXISTS idx_chunks_doc_pg ON chunks(doc_id, ordinal)")
                cur.execute("CREATE INDEX IF NOT EXISTS idx_chunks_page_pg ON chunks(doc_id, page)")
                cur.execute("CREATE INDEX IF NOT EXISTS idx_chunks_lang_pg ON chunks(language)")
                cur.execute("CREATE INDEX IF NOT EXISTS idx_chunks_fts_pg ON chunks USING GIN(search_tsv)")
                cur.execute(
                    "CREATE INDEX IF NOT EXISTS idx_chunks_vec_pg ON chunks "
                    "USING hnsw (embedding_vec vector_cosine_ops)"
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS evaluations (
                        id TEXT PRIMARY KEY,
                        thread_id TEXT NOT NULL,
                        query TEXT NOT NULL,
                        language TEXT NOT NULL,
                        summary TEXT NOT NULL,
                        findings JSONB NOT NULL DEFAULT '[]'::jsonb,
                        citations JSONB NOT NULL DEFAULT '[]'::jsonb,
                        retrieval_trace JSONB NOT NULL DEFAULT '{}'::jsonb,
                        token_usage JSONB NOT NULL DEFAULT '{}'::jsonb,
                        latency_ms INTEGER NOT NULL DEFAULT 0,
                        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
                    )
                    """
                )
                cur.execute(
                    "CREATE INDEX IF NOT EXISTS idx_evaluations_created_pg ON evaluations(created_at DESC)"
                )
            conn.commit()

    # --------------------------------------------------------------- documents
    def create_document(self, document: dict[str, Any]) -> None:
        from psycopg.types.json import Jsonb

        payload = dict(document)
        payload.setdefault("id", str(uuid.uuid4()))
        payload.setdefault("doc_metadata", {})
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO documents
                        (id, filename, content_type, sha256, language, page_count, chunk_count,
                         status, storage_path, doc_metadata, created_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        payload["id"], payload["filename"], payload.get("content_type"),
                        payload["sha256"], payload.get("language", "en"), payload.get("page_count", 0),
                        payload.get("chunk_count", 0), payload.get("status", "ingested"),
                        payload.get("storage_path"), Jsonb(payload.get("doc_metadata") or {}),
                        payload.get("created_at") or _utc_now(),
                    ),
                )
            conn.commit()

    def update_document(self, doc_id: str, fields: dict[str, Any]) -> None:
        from psycopg.types.json import Jsonb

        allowed = {"language", "page_count", "chunk_count", "status", "storage_path", "doc_metadata"}
        payload = {key: value for key, value in fields.items() if key in allowed}
        if not payload:
            return
        if "doc_metadata" in payload:
            payload["doc_metadata"] = Jsonb(payload["doc_metadata"] or {})
        assignments = ", ".join(f"{key}=%s" for key in payload)
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"UPDATE documents SET {assignments} WHERE id=%s", [*payload.values(), doc_id]
                )
            conn.commit()

    def find_document_by_sha(self, sha256: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM documents WHERE sha256=%s", (sha256,))
                row = cur.fetchone()
        return dict(row) if row else None

    def get_document(self, doc_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM documents WHERE id=%s", (doc_id,))
                row = cur.fetchone()
        return dict(row) if row else None

    def list_documents(self, limit: int = 50, offset: int = 0) -> tuple[list[dict[str, Any]], int]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM documents ORDER BY created_at DESC LIMIT %s OFFSET %s",
                    (limit, offset),
                )
                rows = [dict(row) for row in cur.fetchall()]
                cur.execute("SELECT COUNT(*) AS n FROM documents")
                total = int(cur.fetchone()["n"])
        return rows, total

    def delete_document(self, doc_id: str) -> bool:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM documents WHERE id=%s", (doc_id,))
                deleted = cur.rowcount > 0
            conn.commit()
        return deleted

    # ------------------------------------------------------------------ chunks
    def insert_chunks(self, chunks: list[dict[str, Any]]) -> None:
        if not chunks:
            return
        from psycopg.types.json import Jsonb

        columns = (
            "id", "doc_id", "ordinal", "page", "section", "clause", "text",
            "normalized_text", "language", "token_count", "bbox", "anchors",
            "is_table", "table_data", "embedding_vec", "doc_metadata", "created_at",
        )
        rows: list[tuple[Any, ...]] = []
        for chunk in chunks:
            payload = dict(chunk)
            payload.setdefault("id", str(uuid.uuid4()))
            embedding = payload.get("embedding") or []
            if len(embedding) != self.embedding_dim:
                raise ValueError(
                    f"Embedding dimension {len(embedding)} does not match vector({self.embedding_dim})."
                )
            payload["embedding_vec"] = "[" + ",".join(f"{float(value):.7f}" for value in embedding) + "]"
            payload["bbox"] = Jsonb(payload["bbox"]) if payload.get("bbox") else None
            payload["anchors"] = Jsonb(payload.get("anchors") or [])
            payload["table_data"] = Jsonb(payload["table_data"]) if payload.get("table_data") else None
            payload["doc_metadata"] = Jsonb(payload.get("doc_metadata") or {})
            payload["created_at"] = payload.get("created_at") or _utc_now()
            rows.append(tuple(payload.get(column) for column in columns))
        placeholders = ",".join("%s" for _ in columns)
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.executemany(
                    f"INSERT INTO chunks ({','.join(columns)}) VALUES ({placeholders})", rows
                )
            conn.commit()

    def _chunk_select(self) -> str:
        return f"SELECT {_CHUNK_COLUMNS} FROM chunks c JOIN documents d ON d.id = c.doc_id"

    def _normalize_chunk(self, row: dict[str, Any]) -> dict[str, Any]:
        data = dict(row)
        data["bbox"] = data.get("bbox") or None
        data["anchors"] = data.get("anchors") or []
        data["table_data"] = data.get("table_data") or None
        data["is_table"] = bool(data.get("is_table"))
        return data

    def get_chunks(self, doc_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    self._chunk_select() + " WHERE c.doc_id=%s ORDER BY c.ordinal", (doc_id,)
                )
                rows = cur.fetchall()
        return [self._normalize_chunk(row) for row in rows]

    def get_chunk(self, chunk_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(self._chunk_select() + " WHERE c.id=%s", (chunk_id,))
                row = cur.fetchone()
        return self._normalize_chunk(row) if row else None

    def list_chunks(self, doc_ids: list[str] | None = None, limit: int | None = None) -> list[dict[str, Any]]:
        sql = self._chunk_select()
        params: list[Any] = []
        if doc_ids:
            sql += " WHERE c.doc_id = ANY(%s)"
            params.append(doc_ids)
        sql += " ORDER BY c.doc_id, c.ordinal"
        if limit:
            sql += " LIMIT %s"
            params.append(limit)
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                rows = cur.fetchall()
        return [self._normalize_chunk(row) for row in rows]

    # ------------------------------------------------------------------ search
    def dense_search(
        self, query_vector: list[float], doc_ids: list[str] | None, limit: int
    ) -> list[tuple[dict[str, Any], float]]:
        if len(query_vector) != self.embedding_dim:
            raise ValueError(
                f"Query embedding dimension {len(query_vector)} does not match vector({self.embedding_dim})."
            )
        vector = "[" + ",".join(f"{float(value):.7f}" for value in query_vector) + "]"
        sql = (
            f"SELECT {_CHUNK_COLUMNS}, 1 - (c.embedding_vec <=> %s::vector) AS score "
            "FROM chunks c JOIN documents d ON d.id = c.doc_id"
        )
        params: list[Any] = [vector]
        if doc_ids:
            sql += " WHERE c.doc_id = ANY(%s)"
            params.append(doc_ids)
        sql += " ORDER BY c.embedding_vec <=> %s::vector LIMIT %s"
        params.extend([vector, limit])
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                rows = cur.fetchall()
        return [(self._normalize_chunk(row), round(float(row["score"]), 6)) for row in rows]

    def lexical_search(
        self, query: str, doc_ids: list[str] | None, limit: int
    ) -> list[tuple[dict[str, Any], float]]:
        if not tokenize(query):
            return []
        sql = (
            f"SELECT {_CHUNK_COLUMNS}, "
            "ts_rank_cd(c.search_tsv, websearch_to_tsquery('simple', %s)) AS score "
            "FROM chunks c JOIN documents d ON d.id = c.doc_id "
            "WHERE c.search_tsv @@ websearch_to_tsquery('simple', %s)"
        )
        params: list[Any] = [query, query]
        if doc_ids:
            sql += " AND c.doc_id = ANY(%s)"
            params.append(doc_ids)
        sql += " ORDER BY score DESC LIMIT %s"
        params.append(limit)
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                rows = cur.fetchall()
        return [(self._normalize_chunk(row), round(float(row["score"]), 6)) for row in rows]

    # -------------------------------------------------------------- evaluations
    def save_evaluation(self, evaluation: dict[str, Any]) -> None:
        from psycopg.types.json import Jsonb

        payload = dict(evaluation)
        payload.setdefault("id", str(uuid.uuid4()))
        payload.setdefault("created_at", _utc_now())
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO evaluations
                        (id, thread_id, query, language, summary, findings, citations,
                         retrieval_trace, token_usage, latency_ms, created_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        payload["id"], payload["thread_id"], payload["query"], payload["language"],
                        payload["summary"], Jsonb(payload.get("findings") or []),
                        Jsonb(payload.get("citations") or []), Jsonb(payload.get("retrieval_trace") or {}),
                        Jsonb(payload.get("token_usage") or {}), int(payload.get("latency_ms") or 0),
                        payload["created_at"],
                    ),
                )
            conn.commit()

    def get_evaluation(self, evaluation_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM evaluations WHERE id=%s", (evaluation_id,))
                row = cur.fetchone()
        return dict(row) if row else None

    # ------------------------------------------------------------------- health
    def health(self) -> dict[str, Any]:
        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT version() AS version")
                    version = cur.fetchone()["version"]
                    cur.execute("SELECT COUNT(*) AS n FROM documents")
                    documents = int(cur.fetchone()["n"])
                    cur.execute("SELECT COUNT(*) AS n FROM chunks")
                    chunks = int(cur.fetchone()["n"])
                    cur.execute("SELECT extversion FROM pg_extension WHERE extname='vector'")
                    row = cur.fetchone()
                    vector_version = row["extversion"] if row else None
                    cur.execute(
                        "SELECT COUNT(*) AS n FROM pg_indexes WHERE tablename='chunks' AND indexdef LIKE '%hnsw%'"
                    )
                    hnsw = int(cur.fetchone()["n"])
            ok = vector_version is not None and hnsw > 0
            return {
                "ok": ok,
                "backend": "postgres",
                "server": version,
                "documents": documents,
                "chunks": chunks,
                "embedding_dim": self.embedding_dim,
                "vector_index": "pgvector HNSW" if hnsw else "missing",
                "vector_version": vector_version,
            }
        except Exception as exc:
            return {"ok": False, "backend": "postgres", "error": str(exc)}

    def close(self) -> None:
        return None
