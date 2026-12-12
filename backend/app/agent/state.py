from __future__ import annotations

from typing import Any, Literal, TypedDict


class ComplianceState(TypedDict, total=False):
    query: str
    doc_ids: list[str]
    thread_id: str
    language: Literal["ar", "en", "mixed"]
    checks: list[dict[str, Any]]
    plan: dict[str, Any]
    retrieval_query: str
    candidates: list[dict[str, Any]]
    evidence: list[dict[str, Any]]
    retrieval_trace: dict[str, Any]
    findings: list[dict[str, Any]]
    citations: list[dict[str, Any]]
    summary: str
    grounding: dict[str, Any]
    iteration: int
    needs_refinement: bool
    refinement_terms: list[str]
    status: Literal["verified", "insufficient_evidence", "no_findings"]
    token_usage: dict[str, int]
    visits: list[str]
    plan_source: str
    analysis_source: str
    model: str
    trace_id: str
