from __future__ import annotations

import logging
from typing import Any

from app.agent.analyzer import analyze_compliance as run_analysis
from app.agent.analyzer import heuristic_analysis, heuristic_summary
from app.agent.grounding import verify_grounding as run_grounding
from app.agent.planner import expand_terms, plan_query
from app.agent.state import ComplianceState
from app.config import Settings
from app.core.citations import dedupe_citations
from app.core.language import detect_language
from app.core.text import keyword_tokens
from app.llm.base import LLMClient
from app.observability.tracing import Tracer
from app.retrieval.hybrid import HybridSearcher

logger = logging.getLogger(__name__)


def _merge_usage(existing: dict[str, int] | None, new: dict[str, int] | None) -> dict[str, int]:
    merged = {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "llm_calls": 0,
    }
    for source in (existing or {}, new or {}):
        for key in merged:
            merged[key] += int(source.get(key) or 0)
    return merged


def _insufficient_note(language: str) -> str:
    if language in ("ar", "mixed"):
        return "ملاحظة: بعض المتطلبات لم يتم التحقق منها لعدم كفاية الأدلة المسترجعة."
    return "Note: some requirements could not be verified due to insufficient retrieved evidence."


class ComplianceNodes:
    def __init__(
        self,
        searcher: HybridSearcher,
        llm: LLMClient,
        settings: Settings,
        tracer: Tracer,
    ):
        self.searcher = searcher
        self.llm = llm
        self.settings = settings
        self.tracer = tracer

    # ------------------------------------------------------------ classify/plan
    def classify_and_plan(self, state: ComplianceState) -> dict[str, Any]:
        query = state["query"]
        language = detect_language(query)
        with self.tracer.span(
            "graph.classify_and_plan",
            input={"query": query, "language": language},
        ):
            plan, usage, source = plan_query(query, self.llm, self.tracer, language=language)
        search_terms = [term for term in plan.get("search_terms") or [] if term]
        retrieval_query = " ".join([query, *search_terms]).strip()
        if len(retrieval_query) > 1200:
            retrieval_query = retrieval_query[:1200]
        visits = [*(state.get("visits") or []), "classify_and_plan"]
        return {
            "language": language,
            "checks": plan.get("checks") or [],
            "plan": plan,
            "retrieval_query": retrieval_query,
            "evidence": [],
            "candidates": [],
            "findings": [],
            "citations": [],
            "summary": "",
            "grounding": {},
            "retrieval_trace": {},
            "iteration": 0,
            "needs_refinement": False,
            "refinement_terms": [],
            "status": "no_findings",
            "plan_source": source,
            "analysis_source": "",
            "token_usage": _merge_usage(None, usage),
            "visits": visits,
            "model": self.llm.model,
        }

    # ---------------------------------------------------------------- retrieval
    def hybrid_retrieve(self, state: ComplianceState) -> dict[str, Any]:
        query = state.get("retrieval_query") or state["query"]
        doc_ids = state.get("doc_ids") or None
        prior = state.get("evidence") or []
        with self.tracer.span(
            "graph.hybrid_retrieve",
            as_type="retriever",
            input={"query": query, "doc_ids": doc_ids, "iteration": state.get("iteration", 0)},
            metadata={"embedder": self.searcher.embedder.name, "reranker": self.searcher.reranker.name},
        ):
            result = self.searcher.search(query, doc_ids=doc_ids)
        results = result.results
        trace = result.trace
        if state.get("iteration", 0) > 0 and prior:
            merged: dict[str, dict[str, Any]] = {}
            for chunk in [*prior, *results]:
                existing = merged.get(chunk["id"])
                if existing is None or float(chunk.get("score") or 0.0) >= float(existing.get("score") or 0.0):
                    merged[chunk["id"]] = chunk
            results = sorted(
                merged.values(), key=lambda chunk: float(chunk.get("score") or 0.0), reverse=True
            )[: self.settings.retrieval_final_k]
            trace["refinement"] = {
                "merged_prior": len(prior),
                "new_candidates": len(result.results),
                "final": len(results),
            }
        visits = [*(state.get("visits") or []), "hybrid_retrieve"]
        return {
            "evidence": results,
            "candidates": results,
            "retrieval_trace": trace,
            "language": state.get("language") or detect_language(state["query"]),
            "visits": visits,
        }

    # ------------------------------------------------------------------ analyze
    def analyze_compliance(self, state: ComplianceState) -> dict[str, Any]:
        language = state.get("language") or detect_language(state["query"])
        checks = state.get("checks") or []
        evidence = state.get("evidence") or []
        with self.tracer.span(
            "graph.analyze_compliance",
            input={"checks": len(checks), "evidence": len(evidence)},
            metadata={"language": language},
        ):
            if not evidence:
                analysis = heuristic_analysis(state["query"], language, checks, evidence)
                usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "llm_calls": 0}
                source = "heuristic"
            else:
                analysis, usage, source, _model = run_analysis(
                    state["query"],
                    language,
                    checks,
                    evidence,
                    self.llm,
                    self.tracer,
                    max_chars=self.settings.llm_max_context_chars,
                )
        findings = analysis.get("findings") or []
        summary = (analysis.get("summary") or "").strip() or heuristic_summary(language, findings, len(evidence))
        visits = [*(state.get("visits") or []), "analyze_compliance"]
        return {
            "findings": findings,
            "summary": summary,
            "analysis_source": source,
            "token_usage": _merge_usage(state.get("token_usage"), usage),
            "visits": visits,
        }

    # ------------------------------------------------------------------- verify
    def verify_grounding(self, state: ComplianceState) -> dict[str, Any]:
        language = state.get("language") or detect_language(state["query"])
        with self.tracer.span(
            "graph.verify_grounding",
            input={
                "findings": len(state.get("findings") or []),
                "iteration": state.get("iteration", 0),
            },
        ):
            verification = run_grounding(
                state.get("findings") or [],
                state.get("evidence") or [],
                iteration=state.get("iteration", 0),
                max_iterations=self.settings.refine_max_iterations,
                language=language,
            )
        updates: dict[str, Any] = {
            "findings": verification["findings"],
            "citations": verification["citations"],
            "grounding": verification["grounding"],
            "status": verification["status"],
            "iteration": verification["iteration"],
            "needs_refinement": verification["needs_refinement"],
            "refinement_terms": verification["refinement_terms"],
            "visits": [*(state.get("visits") or []), "verify_grounding"],
        }
        if verification["needs_refinement"]:
            terms = list(
                dict.fromkeys([*(state.get("refinement_terms") or []), *verification["refinement_terms"]])
            )
            expanded = expand_terms(terms)
            base = state["query"]
            updates["retrieval_query"] = " ".join([base, *expanded])[:1200]
            updates["refinement_terms"] = terms
            updates["status"] = "insufficient_evidence"
        else:
            insufficient = any(
                finding.get("evidence_status") == "insufficient_evidence"
                for finding in verification["findings"]
            )
            if insufficient and verification["status"] != "insufficient_evidence":
                summary = (state.get("summary") or "").strip()
                note = _insufficient_note(language)
                if note not in summary:
                    updates["summary"] = f"{summary} {note}".strip()
        return updates

    def route_after_verify(self, state: ComplianceState) -> str:
        if state.get("needs_refinement"):
            return "refine"
        return "end"


def flattened_citations(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    citations: list[dict[str, Any]] = []
    for finding in findings:
        citations.extend(finding.get("citations") or [])
    return dedupe_citations(citations)


# Re-export helper for tests.
__all__ = ["ComplianceNodes", "flattened_citations", "keyword_tokens"]
