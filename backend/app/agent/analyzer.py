from __future__ import annotations

import logging
import re
from typing import Any

from pydantic import ValidationError

from app.core.citations import best_quote, citation_payload
from app.core.lexicon import (
    OBLIGATION_CUES,
    PROHIBITION_CUES,
    concept_coverage,
    concept_groups,
    has_cue,
)
from app.core.text import keyword_tokens

_CLAUSE_SPLIT_RE = re.compile(r"(?<=[،,;؛])\s+|(?<=[.!?؟])\s+|\n+")
from app.llm.base import LLMClient, LLMError, parse_json_response
from app.llm.prompts import analyzer_system, analyzer_user
from app.llm.schemas import AnalysisResult, DraftFinding
from app.observability.tracing import Tracer

logger = logging.getLogger(__name__)

_SENSITIVE_TERMS = {
    "personal", "data", "breach", "security", "privacy", "encryption", "disclosure",
    "بيانات", "شخصية", "اختراق", "أمن", "خصوصية", "تشفير", "إفصاح",
}


def _match_terms(terms: set[str], tokens: set[str]) -> int:
    matched = 0
    for term in terms:
        if term in tokens:
            matched += 1
            continue
        if len(term) < 4:
            continue
        prefix = term[:5]
        if any(
            len(token) >= 4 and (token.startswith(prefix) or term.startswith(token[:5]) or term in token or token in term)
            for token in tokens
        ):
            matched += 1
    return matched


def _overlap(terms: set[str], text: str) -> float:
    if not terms:
        return 0.0
    tokens = set(keyword_tokens(text, limit=400))
    return _match_terms(terms, tokens) / len(terms)


def _risk_for(status: str, text: str) -> str:
    if status == "compliant":
        return "low"
    tokens = set(keyword_tokens(text))
    sensitive = bool(tokens & _SENSITIVE_TERMS)
    if status == "non_compliant":
        return "high" if sensitive else "medium"
    return "medium" if sensitive else "low"


def _finding(
    *,
    finding_id: str,
    requirement: str,
    status: str,
    rationale: str,
    risk_level: str,
    confidence: float,
    citations: list[dict[str, Any]],
    remediation: str | None = None,
) -> dict[str, Any]:
    return {
        "id": finding_id,
        "requirement": requirement,
        "status": status,
        "rationale": rationale,
        "risk_level": risk_level,
        "confidence": round(max(0.0, min(1.0, confidence)), 2),
        "citations": citations,
        "remediation": remediation,
        "evidence_status": "sufficient" if citations else "insufficient_evidence",
    }


def _focus_quote(quote: str, terms: list[str]) -> str:
    """Narrow a quote that mixes an obligation with an unrelated restriction.

    A single policy chunk frequently contains several clauses. If the whole
    chunk mentions both "must" and "must not", the cue logic would otherwise
    mark a straightforward requirement as unclear. Pick the clause with the
    best requirement-term overlap that expresses only one kind of cue.
    """
    if not quote:
        return quote
    if not (has_cue(quote, OBLIGATION_CUES) and has_cue(quote, PROHIBITION_CUES)):
        return quote
    term_set = set(terms)
    best: tuple[float, str] | None = None
    for segment in _CLAUSE_SPLIT_RE.split(quote):
        segment = segment.strip(" .،,;؛")
        if len(segment) < 12:
            continue
        obligations = has_cue(segment, OBLIGATION_CUES)
        prohibitions = has_cue(segment, PROHIBITION_CUES)
        if obligations and prohibitions:
            continue
        if not (obligations or prohibitions):
            continue
        overlap = len(set(keyword_tokens(segment, limit=80)) & term_set)
        score = overlap / max(len(term_set), 1)
        if best is None or score > best[0]:
            best = (score, segment)
    return best[1] if best else quote


def heuristic_analysis(
    query: str,
    language: str,
    checks: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    for index, check in enumerate(checks, start=1):
        requirement = check.get("requirement") or query
        terms = set(check.get("keywords") or []) or set(keyword_tokens(requirement, limit=20))
        groups = concept_groups(list(terms))
        scored: list[tuple[float, dict[str, Any] | None, dict[str, object]]] = []
        for chunk in evidence:
            stats = concept_coverage(groups, chunk.get("text") or "")
            scored.append((float(stats["coverage"]), chunk, stats))
        scored.sort(key=lambda item: item[0], reverse=True)
        best_score, best_chunk, best_stats = scored[0] if scored else (0.0, None, {})
        citation: dict[str, Any] = []
        status = "unclear"
        rationale = ""
        confidence = 0.25
        if best_chunk is not None and best_score >= 0.12:
            text = best_chunk.get("text") or ""
            quote = _focus_quote(best_quote(text, list(terms), max_chars=300), list(terms))
            citation = [citation_payload(best_chunk, quote)]
            citation[0]["score"] = round(best_score, 4)
            # Cue detection must stay inside the quoted clause. A policy chunk
            # can contain both an obligation and an unrelated prohibition.
            obligations = has_cue(quote, OBLIGATION_CUES)
            prohibitions = has_cue(quote, PROHIBITION_CUES)
            critical_missing = list(best_stats.get("critical_missing") or [])
            if best_score >= 0.45 and not critical_missing:
                if obligations and prohibitions:
                    status = "unclear"
                    rationale = (
                        f"يشير النص إلى التزام وحظر في الوقت نفسه، ما يتطلب مراجعة بشرية: «{quote}»."
                        if language in ("ar", "mixed")
                        else f"The evidence contains both an obligation and a restriction, requiring human review: “{quote}”."
                    )
                    confidence = 0.35
                elif prohibitions:
                    status = "non_compliant"
                    rationale = (
                        f"تنص السياسة على قيد أو حظر: «{quote}»، وهو ما يتعارض مع المتطلب كما ورد."
                        if language in ("ar", "mixed")
                        else f"The policy imposes a restriction: “{quote}”. This conflicts with the requirement as stated."
                    )
                    confidence = min(0.85, 0.4 + best_score)
                else:
                    status = "compliant"
                    rationale = (
                        f"يدعم النص المتطلب: «{quote}»."
                        if language in ("ar", "mixed")
                        else f"The evidence supports the requirement: “{quote}”."
                    )
                    confidence = min(0.9, 0.45 + best_score)
            else:
                status = "unclear"
                missing_note = (
                    f" المفاهيم غير المغطاة: {', '.join(critical_missing)}."
                    if critical_missing and language in ("ar", "mixed")
                    else f" Uncovered concepts: {', '.join(critical_missing)}."
                    if critical_missing
                    else ""
                )
                rationale = (
                    f"الأدلة المسترجعة غير حاسمة: «{quote}». قد يلزم نص سياسة إضافي.{missing_note}"
                    if language in ("ar", "mixed")
                    else f"The retrieved evidence is not decisive: “{quote}”. Additional policy text may be required.{missing_note}"
                )
                confidence = 0.3
        else:
            status = "unclear"
            rationale = (
                "لم يُعثر على دليل كافٍ في الوثائق المفهرسة للتحقق من هذا المتطلب."
                if language in ("ar", "mixed")
                else "No sufficient evidence was found in the indexed documents to verify this requirement."
            )
            confidence = 0.15
        findings.append(
            _finding(
                finding_id=f"F{index}",
                requirement=requirement,
                status=status,
                rationale=rationale,
                risk_level=_risk_for(status, (best_chunk or {}).get("text", "")),
                confidence=confidence,
                citations=citation,
            )
        )
    return {"summary": heuristic_summary(language, findings, len(evidence)), "findings": findings}


def heuristic_summary(language: str, findings: list[dict[str, Any]], evidence_count: int) -> str:
    counts = {"compliant": 0, "non_compliant": 0, "unclear": 0}
    for finding in findings:
        counts[finding.get("status", "unclear")] = counts.get(finding.get("status", "unclear"), 0) + 1
    if language in ("ar", "mixed"):
        if evidence_count == 0:
            return "لم يتم العثور على أدلة ذات صلة في الوثائق المفهرسة؛ لا يمكن تأكيد الامتثال."
        return (
            f"تم تقييم {len(findings)} متطلباً مقابل {evidence_count} مقطع دليل: "
            f"{counts['compliant']} متوافق، {counts['non_compliant']} غير متوافق، "
            f"{counts['unclear']} غير واضح."
        )
    if evidence_count == 0:
        return "No relevant evidence was found in the indexed documents; compliance cannot be confirmed."
    return (
        f"Evaluated {len(findings)} requirement(s) against {evidence_count} evidence chunk(s): "
        f"{counts['compliant']} compliant, {counts['non_compliant']} non-compliant, "
        f"{counts['unclear']} unclear."
    )


def _normalize_status(status: str) -> str:
    value = (status or "").strip().lower().replace("-", "_").replace(" ", "_")
    if value in ("compliant", "met", "pass", "satisfied"):
        return "compliant"
    if value in ("non_compliant", "not_compliant", "violation", "fail", "unmet"):
        return "non_compliant"
    return "unclear"


def _normalize_risk(risk: str) -> str:
    value = (risk or "").strip().lower()
    return value if value in ("low", "medium", "high", "critical") else "medium"


def _map_drafts_to_checks(
    drafts: list[DraftFinding], checks: list[dict[str, Any]], evidence_by_id: dict[str, dict[str, Any]], language: str
) -> list[dict[str, Any]]:
    remaining = list(drafts)
    findings: list[dict[str, Any]] = []
    for index, check in enumerate(checks, start=1):
        requirement = check.get("requirement") or ""
        requirement_terms = set(keyword_tokens(requirement, limit=16))
        matched: DraftFinding | None = None
        for draft in remaining:
            id_match = draft.id in {check.get("id"), f"F{index}", f"C{index}"}
            overlap = _overlap(requirement_terms, draft.requirement or "")
            if id_match or overlap >= 0.4:
                matched = draft
                break
        if matched is None and remaining:
            matched = remaining[0]
        if matched is not None:
            remaining.remove(matched)
        if matched is None:
            findings.append(
                _finding(
                    finding_id=f"F{index}",
                    requirement=requirement,
                    status="unclear",
                    rationale=(
                        "لم يُعد النموذج نتيجة لهذا المتطلب؛ لا يمكن تأكيد الامتثال."
                        if language in ("ar", "mixed")
                        else "The model returned no finding for this requirement; compliance cannot be confirmed."
                    ),
                    risk_level="medium",
                    confidence=0.1,
                    citations=[],
                )
            )
            continue
        citations: list[dict[str, Any]] = []
        for citation in matched.citations:
            chunk = evidence_by_id.get(citation.chunk_id)
            if chunk is None:
                continue
            quote = citation.quote.strip()
            if not quote:
                quote = best_quote(chunk.get("text") or "", list(set(keyword_tokens(requirement))), max_chars=300)
            payload = citation_payload(chunk, quote)
            payload["score"] = chunk.get("score")
            citations.append(payload)
        status = _normalize_status(matched.status)
        finding = _finding(
            finding_id=f"F{index}",
            requirement=matched.requirement or requirement,
            status=status,
            rationale=matched.rationale or "",
            risk_level=_normalize_risk(matched.risk_level),
            confidence=matched.confidence,
            citations=citations,
            remediation=matched.remediation,
        )
        if status in ("compliant", "non_compliant") and not citations:
            finding["evidence_status"] = "insufficient_evidence"
        elif citations:
            finding["evidence_status"] = "sufficient" if status != "unclear" else "partial"
        findings.append(finding)
    return findings


def analyze_compliance(
    query: str,
    language: str,
    checks: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    llm: LLMClient,
    tracer: Tracer,
    *,
    max_chars: int = 24_000,
) -> tuple[dict[str, Any], dict[str, int], str, str]:
    usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "llm_calls": 0}
    heuristic = heuristic_analysis(query, language, checks, evidence)
    try:
        with tracer.span(
            "llm.analyze_compliance",
            as_type="generation",
            input={"query": query, "checks": len(checks), "evidence": len(evidence)},
            metadata={"model": llm.model, "provider": llm.name},
        ) as observation:
            result = llm.complete(
                analyzer_system(language),
                analyzer_user(query, language, checks, evidence, max_chars=max_chars),
                json_mode=True,
                temperature=0.0,
            )
            usage = {
                "prompt_tokens": result.usage.get("prompt_tokens", 0),
                "completion_tokens": result.usage.get("completion_tokens", 0),
                "total_tokens": result.usage.get("total_tokens", 0),
                "llm_calls": 1,
            }
            if observation is not None:
                tracer.update_generation(
                    model=result.model,
                    usage=result.usage,
                    output={"chars": len(result.text)},
                    metadata={"node": "analyze_compliance"},
                )
        if not result.text.strip():
            return heuristic, usage, "heuristic", llm.model
        payload = parse_json_response(result.text)
        if not payload:
            logger.warning("Analyzer returned non-JSON output; using extractive fallback")
            return heuristic, usage, "heuristic", llm.model
        raw_findings = payload.get("findings") or []
        for raw in raw_findings:
            if isinstance(raw, dict):
                raw["status"] = _normalize_status(str(raw.get("status") or "unclear"))
        payload["findings"] = raw_findings
        analysis = AnalysisResult.model_validate(payload)
        evidence_by_id = {chunk["id"]: chunk for chunk in evidence}
        findings = _map_drafts_to_checks(analysis.findings, checks, evidence_by_id, language)
        summary = analysis.summary.strip() or heuristic["summary"]
        if not any(finding["status"] in ("compliant", "non_compliant") for finding in findings):
            summary = heuristic["summary"]
        return {"summary": summary, "findings": findings}, usage, "llm", llm.model
    except (LLMError, ValidationError, ValueError, TypeError) as exc:
        logger.warning("LLM analyzer failed (%s); using extractive fallback", exc)
        return heuristic, usage, "heuristic", llm.model
