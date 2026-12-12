from __future__ import annotations

import copy
import logging
from typing import Any

from app.core.citations import dedupe_citations, normalize_for_match, quote_support_ratio
from app.core.text import keyword_tokens

logger = logging.getLogger(__name__)

SUPPORT_THRESHOLD = 0.65
MIN_QUOTE_CHARS = 8


def _caveat(language: str) -> str:
    if language in ("ar", "mixed"):
        return "تم تصنيف هذا المتطلب كغير محسوم لعدم كفاية الأدلة المسترجعة بعد جولة تحسين واحدة."
    return "This requirement is marked unclear because retrieved evidence remained insufficient after one refinement round."


def _refinement_terms(findings: list[dict[str, Any]], failed_ids: list[str]) -> list[str]:
    terms: list[str] = []
    seen: set[str] = set()
    for finding in findings:
        if finding.get("id") not in failed_ids:
            continue
        for token in keyword_tokens(finding.get("requirement", ""), limit=12):
            if token not in seen:
                seen.add(token)
                terms.append(token)
    return terms[:20]


def verify_grounding(
    findings: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    *,
    iteration: int = 0,
    max_iterations: int = 1,
    language: str = "en",
) -> dict[str, Any]:
    """Validate every citation against retrieved evidence.

    Returns sanitized findings, flattened citations, a grounding report, and
    the refinement decision. On the final allowed pass, unsupported assertions
    are downgraded to ``unclear`` rather than presented as facts.
    """
    evidence_by_id = {chunk["id"]: chunk for chunk in evidence}
    sanitized: list[dict[str, Any]] = []
    unsupported: list[dict[str, Any]] = []
    checked_citations = 0
    supported_citations = 0
    failed_assertion_ids: list[str] = []
    missing_evidence_ids: list[str] = []

    for original in findings:
        finding = copy.deepcopy(original)
        citations = finding.get("citations") or []
        supported: list[dict[str, Any]] = []
        for citation in citations:
            checked_citations += 1
            chunk_id = citation.get("chunk_id")
            chunk = evidence_by_id.get(chunk_id)
            if chunk is None:
                unsupported.append(
                    {
                        "finding_id": finding.get("id"),
                        "chunk_id": chunk_id,
                        "reason": "citation references a chunk that was not retrieved",
                    }
                )
                continue
            quote = (citation.get("quote") or "").strip()
            ratio = quote_support_ratio(quote, chunk.get("text") or "")
            if len(normalize_for_match(quote)) < MIN_QUOTE_CHARS:
                unsupported.append(
                    {
                        "finding_id": finding.get("id"),
                        "chunk_id": chunk_id,
                        "reason": "quote is missing or too short to verify",
                        "ratio": ratio,
                    }
                )
                continue
            if ratio < SUPPORT_THRESHOLD:
                unsupported.append(
                    {
                        "finding_id": finding.get("id"),
                        "chunk_id": chunk_id,
                        "reason": "quote is not sufficiently supported by the cited chunk",
                        "ratio": ratio,
                        "quote": quote[:160],
                    }
                )
                continue
            verified_citation = dict(citation)
            verified_citation["ratio"] = ratio
            supported.append(verified_citation)
            supported_citations += 1
        finding["citations"] = supported
        status = finding.get("status", "unclear")
        if supported:
            finding["evidence_status"] = "sufficient" if status != "unclear" else "partial"
        else:
            finding["evidence_status"] = "insufficient_evidence"
            missing_evidence_ids.append(finding.get("id"))
        if status in ("compliant", "non_compliant") and not supported:
            failed_assertion_ids.append(finding.get("id"))
        sanitized.append(finding)

    can_refine = iteration < max_iterations
    needs_refinement = bool(can_refine and (failed_assertion_ids or unsupported or missing_evidence_ids))
    next_iteration = iteration + 1 if needs_refinement else iteration

    if not needs_refinement:
        for finding in sanitized:
            if finding.get("status") in ("compliant", "non_compliant") and not finding.get("citations"):
                finding["status"] = "unclear"
                finding["evidence_status"] = "insufficient_evidence"
                finding["confidence"] = min(float(finding.get("confidence") or 0.2), 0.2)
                rationale = (finding.get("rationale") or "").rstrip()
                finding["rationale"] = f"{rationale} {_caveat(language)}".strip()
            elif not finding.get("citations"):
                finding["evidence_status"] = "insufficient_evidence"
        # Recompute after downgrades.
        failed_assertion_ids = [
            finding["id"]
            for finding in sanitized
            if finding.get("status") in ("compliant", "non_compliant") and not finding.get("citations")
        ]

    flattened: list[dict[str, Any]] = []
    for finding in sanitized:
        for citation in finding.get("citations") or []:
            flattened.append(citation)
    flattened = dedupe_citations(flattened)

    total_findings = len(sanitized)
    supported_findings = sum(1 for finding in sanitized if finding.get("citations"))
    fully_grounded = bool(sanitized) and all(
        finding.get("citations") and finding.get("status") != "unclear" for finding in sanitized
    )
    if total_findings == 0:
        status = "no_findings"
    elif not fully_grounded or supported_findings == 0:
        # An unclear / partially grounded requirement is explicitly signalled
        # rather than being presented as a fully verified compliance answer.
        status = "insufficient_evidence"
    else:
        status = "verified"
    if needs_refinement:
        status = "insufficient_evidence"
    verified = status == "verified" and not failed_assertion_ids

    notes = ""
    if needs_refinement:
        notes = "Unsupported or missing citations detected; one refined retrieval round is scheduled."
    elif status == "insufficient_evidence" and supported_findings == 0:
        notes = "No finding could be grounded in the retrieved evidence; no compliance claim is asserted."
    elif status == "insufficient_evidence":
        notes = "Some requirements remain unclear or only partially grounded; see individual findings."
    else:
        notes = "All findings are backed by verbatim evidence quotes and were fully verified."

    report = {
        "verified": verified,
        "status": status,
        "checked_findings": total_findings,
        "checked_citations": checked_citations,
        "supported_citations": supported_citations,
        "support_ratio": round(supported_citations / checked_citations, 4) if checked_citations else 0.0,
        "unsupported": unsupported,
        "insufficient_evidence_finding_ids": sorted(
            {finding.get("id") for finding in sanitized if not finding.get("citations")}
        ),
        "refined": iteration > 0,
        "iterations": next_iteration,
        "notes": notes,
    }
    return {
        "findings": sanitized,
        "citations": flattened,
        "grounding": report,
        "iteration": next_iteration,
        "needs_refinement": needs_refinement,
        "refinement_terms": _refinement_terms(sanitized, failed_assertion_ids),
        "status": status,
    }
