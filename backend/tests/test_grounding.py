from __future__ import annotations

from app.agent.grounding import verify_grounding


def _finding(finding_id: str, status: str, chunk_id: str | None, quote: str) -> dict:
    citations = [{"chunk_id": chunk_id, "quote": quote}] if chunk_id else []
    return {
        "id": finding_id,
        "requirement": "All personal data must be encrypted at rest.",
        "status": status,
        "rationale": "Evidence review.",
        "risk_level": "high",
        "confidence": 0.8,
        "citations": citations,
        "evidence_status": "sufficient",
    }


def test_exact_quote_is_supported(runtime, ingested_en):
    chunk = runtime.store.get_chunks(ingested_en["document"]["id"])[0]
    quote = chunk["text"][:160]
    result = verify_grounding(
        [_finding("F1", "compliant", chunk["id"], quote)],
        [chunk],
        iteration=0,
        max_iterations=1,
        language="en",
    )
    assert result["needs_refinement"] is False
    assert result["grounding"]["support_ratio"] == 1.0
    assert result["grounding"]["status"] == "verified"
    assert result["grounding"]["verified"] is True
    assert result["findings"][0]["citations"][0]["quote"] == quote
    assert result["citations"]


def test_fabricated_quote_triggers_refinement_then_insufficient_evidence(runtime, ingested_en):
    chunk = runtime.store.get_chunks(ingested_en["document"]["id"])[0]
    fabricated = "The company moonlights as a bakery and sells pastries on Tuesdays."
    first = verify_grounding(
        [_finding("F1", "compliant", chunk["id"], fabricated)],
        [chunk],
        iteration=0,
        max_iterations=1,
        language="en",
    )
    assert first["needs_refinement"] is True
    assert first["iteration"] == 1
    assert first["grounding"]["unsupported"]
    assert first["grounding"]["unsupported"][0]["reason"]

    final = verify_grounding(
        first["findings"],
        [chunk],
        iteration=1,
        max_iterations=1,
        language="en",
    )
    assert final["needs_refinement"] is False
    assert final["status"] == "insufficient_evidence"
    finding = final["findings"][0]
    assert finding["status"] == "unclear"
    assert finding["evidence_status"] == "insufficient_evidence"
    assert finding["citations"] == []
    assert "insufficient" in finding["rationale"].lower()
    assert final["citations"] == []


def test_unknown_chunk_id_is_rejected(runtime, ingested_en):
    chunk = runtime.store.get_chunks(ingested_en["document"]["id"])[0]
    result = verify_grounding(
        [_finding("F1", "non_compliant", "does-not-exist", chunk["text"][:100])],
        [chunk],
        iteration=0,
        max_iterations=0,
        language="en",
    )
    assert result["grounding"]["support_ratio"] == 0.0
    assert any("not retrieved" in item["reason"] for item in result["grounding"]["unsupported"])


def test_partial_grounding_keeps_supported_finding(runtime, ingested_en):
    chunk = runtime.store.get_chunks(ingested_en["document"]["id"])[0]
    findings = [
        _finding("F1", "compliant", chunk["id"], chunk["text"][:120]),
        _finding("F2", "non_compliant", chunk["id"], "An invented prohibition that is absent."),
    ]
    result = verify_grounding(
        findings, [chunk], iteration=0, max_iterations=0, language="en"
    )
    assert result["findings"][0]["citations"]
    assert result["findings"][1]["citations"] == []
    assert result["findings"][1]["status"] == "unclear"
    assert result["status"] == "insufficient_evidence"
    assert result["grounding"]["checked_citations"] == 2
    assert result["grounding"]["supported_citations"] == 1


def test_arabic_insufficiency_note_is_localized(runtime, ingested_ar):
    chunk = runtime.store.get_chunks(ingested_ar["document"]["id"])[0]
    result = verify_grounding(
        [_finding("F1", "compliant", chunk["id"], "نص مختلق لا وجود له في الوثيقة.")],
        [chunk],
        iteration=0,
        max_iterations=0,
        language="ar",
    )
    assert "غير محسوم" in result["findings"][0]["rationale"]
    assert result["status"] == "insufficient_evidence"
