from __future__ import annotations

from app.embeddings.rerank import HeuristicReranker
from app.retrieval.rrf import reciprocal_rank_fusion
from app.runtime import Runtime


def test_hybrid_search_returns_dense_lexical_and_reranked(runtime: Runtime, ingested_en, ingested_ar):
    result = runtime.searcher.search("كم مدة الاحتفاظ بالبيانات الشخصية؟")
    assert result.results
    trace = result.trace
    assert trace["counts"]["dense"] > 0
    assert trace["counts"]["lexical"] > 0
    assert trace["counts"]["fused"] > 0
    assert trace["counts"]["final"] > 0
    assert trace["dense"] and trace["lexical"] and trace["reranked"]
    assert trace["embedder"] == "hashing-multilingual"
    assert trace["reranker"] == "heuristic-lexical-dense"
    assert any(chunk["doc_id"] == ingested_en["document"]["id"] for chunk in result.results)


def test_document_filter_restricts_results(runtime: Runtime, ingested_en, ingested_ar):
    en_id = ingested_en["document"]["id"]
    ar_id = ingested_ar["document"]["id"]
    result = runtime.searcher.search("data retention", doc_ids=[en_id])
    assert result.results
    assert all(chunk["doc_id"] == en_id for chunk in result.results)
    assert all(chunk["doc_id"] != ar_id for chunk in result.results)


def test_empty_document_filter_returns_empty(runtime: Runtime, ingested_en):
    result = runtime.searcher.search("encryption", doc_ids=[])
    assert result.results == []
    assert result.trace["counts"]["final"] == 0


def test_arabic_query_prefers_arabic_policy(runtime: Runtime, ingested_en, ingested_ar):
    result = runtime.searcher.search("الإبلاغ عن اختراق البيانات الشخصية")
    assert result.results
    ar_id = ingested_ar["document"]["id"]
    top_doc_ids = [chunk["doc_id"] for chunk in result.results[:3]]
    assert ar_id in top_doc_ids


def test_reranker_orders_lexical_match_above_dense_noise():
    candidates = [
        {
            "id": "noise",
            "text": "Quarterly travel reimbursement and cafeteria opening hours.",
            "dense_score": 0.9,
            "fused_score": 0.03,
            "lexical_score": 0.0,
            "section": "Facilities",
            "page": 1,
        },
        {
            "id": "relevant",
            "text": "All personal data must be encrypted at rest using AES-256.",
            "dense_score": 0.2,
            "fused_score": 0.02,
            "lexical_score": 3.0,
            "section": "Article 1 Data Protection",
            "page": 1,
        },
    ]
    reranked = HeuristicReranker().rerank("encryption at rest personal data", candidates, top_n=2)
    assert reranked[0]["id"] == "relevant"
    assert reranked[0]["rerank_score"] > reranked[1]["rerank_score"]


def test_rrf_fusion_provenance_and_order():
    a = {"id": "a", "text": "a"}
    b = {"id": "b", "text": "b"}
    c = {"id": "c", "text": "c"}
    fused = reciprocal_rank_fusion(
        [
            ("dense", [(a, 0.9), (b, 0.8), (c, 0.7)]),
            ("lexical", [(b, 5.0), (c, 4.0)]),
        ],
        k=60,
    )
    assert [item["id"] for item in fused][0] == "b"
    by_id = {item["id"]: item for item in fused}
    assert by_id["a"]["ranks"]["dense"] == 1
    assert by_id["a"]["ranks"].get("lexical") is None
    assert by_id["b"]["ranks"] == {"dense": 2, "lexical": 1}
    assert by_id["b"]["fused_score"] > by_id["a"]["fused_score"]
    assert by_id["a"]["dense_score"] == 0.9
    assert by_id["b"]["lexical_score"] == 5.0
