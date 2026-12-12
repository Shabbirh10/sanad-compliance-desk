from __future__ import annotations

from app.services.ingestion import DocumentNotFound


def test_graph_classifies_retrieves_analyzes_and_verifies(runtime, ingested_en):
    state = runtime.agent.run(
        "Does the policy require encryption at rest?", thread_id="graph-en-1"
    )
    assert state["language"] == "en"
    assert state["visits"][:4] == [
        "classify_and_plan",
        "hybrid_retrieve",
        "analyze_compliance",
        "verify_grounding",
    ]
    assert state["status"] == "verified"
    assert state["findings"]
    assert state["citations"]
    assert state["findings"][0]["status"] == "compliant"
    assert state["grounding"]["verified"] is True
    assert state["grounding"]["support_ratio"] == 1.0
    assert state["retrieval_trace"]["counts"]["final"] > 0
    assert state["iteration"] == 0
    assert state["analysis_source"] == "heuristic"  # fake LLM -> extractive fallback
    assert state["token_usage"]["llm_calls"] == 2  # planner + analyzer attempts


def test_graph_handles_arabic_query_and_direction(runtime, ingested_ar):
    response = runtime.compliance.evaluate("كم مدة الاحتفاظ بالبيانات الشخصية؟")
    assert response.language == "ar"
    assert response.direction == "rtl"
    assert response.status == "verified"
    assert response.findings[0].status == "compliant"
    assert response.citations
    assert "الاحتفاظ" in response.summary or "متطلب" in response.summary


def test_graph_refines_once_then_returns_insufficient_evidence(runtime, ingested_en):
    state = runtime.agent.run("What is the color of the moon?", thread_id="graph-nonsense")
    assert state["status"] == "insufficient_evidence"
    assert state["iteration"] == 1
    assert state["needs_refinement"] is False
    assert state["visits"].count("hybrid_retrieve") == 2
    assert state["visits"].count("verify_grounding") == 2
    assert len(state["visits"]) == 7
    assert state["citations"] == []
    assert all(finding["evidence_status"] == "insufficient_evidence" for finding in state["findings"])
    assert state["grounding"]["refined"] is True


def test_thread_reuse_does_not_leak_previous_visits_or_findings(runtime, ingested_en):
    first = runtime.agent.run("Does the policy require encryption at rest?", thread_id="graph-reuse")
    assert len(first["visits"]) == 4
    second = runtime.agent.run("What is the retention period?", thread_id="graph-reuse")
    assert len(second["visits"]) == 4
    assert second["query"] == "What is the retention period?"
    assert all("retention" in finding["requirement"].lower() for finding in second["findings"])


def test_compliance_service_persists_evaluation_and_trace(runtime, ingested_en):
    response = runtime.compliance.evaluate(
        "Does the policy require encryption at rest?",
        doc_ids=[ingested_en["document"]["id"]],
        trace_id="tr_test_123",
    )
    assert response.evaluation_id
    assert response.retrieval_trace["trace_id"] == "tr_test_123"
    assert response.usage is not None
    stored = runtime.store.get_evaluation(response.evaluation_id)
    assert stored is not None
    assert stored["query"] == response.query
    assert stored["findings"]
    assert stored["thread_id"] == response.thread_id


def test_compliance_service_rejects_unknown_document(runtime):
    import pytest

    with pytest.raises(DocumentNotFound):
        runtime.compliance.evaluate("Does the policy require encryption?", doc_ids=["missing"])
