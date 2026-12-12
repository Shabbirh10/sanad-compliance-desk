"""PostgreSQL + pgvector integration tests.

These run only when ``TEST_POSTGRES_URL`` points at a reachable database with
the ``vector`` and ``pg_trgm`` extensions available (the Compose ``db`` service
qualifies). The store creates its own schema on first use.

Example:
    docker compose up -d db
    TEST_POSTGRES_URL=postgresql://sanad:sanad@localhost:5432/sanad \
        PYTHONPATH=backend .venv/bin/pytest -q -m postgres
"""

from __future__ import annotations

import math
import os
import uuid

import pytest

pytestmark = pytest.mark.postgres

DSN = os.environ.get("TEST_POSTGRES_URL")

pytest.importorskip("psycopg")


def _vector(dim: int, seed: int) -> list[float]:
    """Deterministic, normalized pseudo-embedding for search assertions."""
    values = [math.sin((index + 1) * (seed + 1) * 0.37) for index in range(dim)]
    norm = math.sqrt(sum(value * value for value in values)) or 1.0
    return [value / norm for value in values]


@pytest.fixture()
def store():
    if not DSN:
        pytest.skip("TEST_POSTGRES_URL is not set")
    from app.db.postgres_store import PostgresStore

    instance = PostgresStore(DSN, embedding_dim=64)
    yield instance
    instance.close()


def test_postgres_store_roundtrip_and_hybrid_search(store) -> None:
    doc_id = str(uuid.uuid4())
    sha = uuid.uuid4().hex
    first_id, second_id = str(uuid.uuid4()), str(uuid.uuid4())
    doc = {
        "id": doc_id,
        "filename": "pg-integration-policy.txt",
        "content_type": "text/plain",
        "sha256": sha,
        "language": "en",
        "page_count": 1,
        "chunk_count": 2,
        "storage_path": f"/tmp/{sha}.txt",
        "doc_metadata": {"source": "pytest"},
    }
    chunks = [
        {
            "id": first_id,
            "doc_id": doc_id,
            "ordinal": 0,
            "page": 1,
            "section": "Security",
            "clause": "1.1",
            "text": "All customer data must be encrypted at rest using AES-256.",
            "normalized_text": "all customer data must be encrypted at rest using aes 256",
            "language": "en",
            "token_count": 11,
            "bbox": [72.0, 100.0, 300.0, 130.0],
            "anchors": [{"text": "AES-256", "bbox": [200.0, 100.0, 260.0, 130.0]}],
            "is_table": False,
            "table_data": None,
            "doc_metadata": {"source": "pytest"},
            "embedding": _vector(64, seed=1),
        },
        {
            "id": second_id,
            "doc_id": doc_id,
            "ordinal": 1,
            "page": 1,
            "section": "Retention",
            "clause": "1.2",
            "text": "Personal data is retained for no longer than five years.",
            "normalized_text": "personal data is retained for no longer than five years",
            "language": "en",
            "token_count": 11,
            "bbox": None,
            "anchors": [],
            "is_table": False,
            "table_data": None,
            "doc_metadata": {},
            "embedding": _vector(64, seed=2),
        },
    ]

    try:
        store.create_document(doc)
        store.insert_chunks(chunks)

        assert store.find_document_by_sha(sha)["id"] == doc_id
        assert store.get_document(doc_id)["filename"] == doc["filename"]
        listed, total = store.list_documents(limit=10)
        assert doc_id in {row["id"] for row in listed}
        assert total >= 1

        stored = store.get_chunks(doc_id)
        assert [chunk["id"] for chunk in stored] == [first_id, second_id]
        assert stored[0]["anchors"][0]["text"] == "AES-256"
        assert stored[0]["doc_filename"] == doc["filename"]

        dense = store.dense_search(_vector(64, seed=1), [doc_id], limit=2)
        assert dense[0][0]["id"] == first_id
        assert 0.0 <= dense[0][1] <= 1.000001

        lexical = store.lexical_search("encrypted customer data", [doc_id], limit=2)
        assert lexical and lexical[0][0]["id"] == first_id

        scoped_out = store.lexical_search("encrypted customer data", [str(uuid.uuid4())], limit=2)
        assert scoped_out == []

        evaluation_id = str(uuid.uuid4())
        store.save_evaluation(
            {
                "id": evaluation_id,
                "thread_id": str(uuid.uuid4()),
                "query": "Is data encrypted?",
                "language": "en",
                "summary": "One requirement found.",
                "findings": [{"title": "Encryption", "status": "compliant"}],
                "citations": [{"chunk_id": first_id, "page": 1}],
                "retrieval_trace": {"dense": 1, "lexical": 1},
                "token_usage": {"total_tokens": 12},
                "latency_ms": 42,
            }
        )
        saved = store.get_evaluation(evaluation_id)
        assert saved is not None
        assert saved["findings"][0]["title"] == "Encryption"
        assert saved["latency_ms"] == 42

        health = store.health()
        assert health["ok"] is True
        assert health["vector_index"] == "pgvector HNSW"
        assert health["documents"] >= 1
    finally:
        store.delete_document(doc_id)


def test_postgres_store_rejects_bad_embedding_dimension(store) -> None:
    doc_id = str(uuid.uuid4())
    sha = uuid.uuid4().hex
    store.create_document(
        {
            "id": doc_id,
            "filename": "bad-dim.txt",
            "content_type": "text/plain",
            "sha256": sha,
            "language": "en",
            "page_count": 1,
            "chunk_count": 1,
            "doc_metadata": {},
        }
    )
    try:
        with pytest.raises(ValueError, match="Embedding dimension"):
            store.insert_chunks(
                [
                    {
                        "id": str(uuid.uuid4()),
                        "doc_id": doc_id,
                        "ordinal": 0,
                        "page": 1,
                        "text": "short",
                        "normalized_text": "short",
                        "language": "en",
                        "token_count": 1,
                        "embedding": [1.0, 0.0, 0.0],
                    }
                ]
            )
    finally:
        store.delete_document(doc_id)
