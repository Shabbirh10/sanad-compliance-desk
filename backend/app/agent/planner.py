from __future__ import annotations

import logging
from typing import Any

from pydantic import ValidationError

from app.core.lexicon import TERM_MAP, arabic_variants, canonical_concept
from app.core.language import detect_language
from app.core.text import keyword_tokens, split_requirements
from app.llm.base import LLMClient, LLMError, parse_json_response
from app.llm.prompts import planner_system, planner_user
from app.llm.schemas import Plan
from app.observability.tracing import Tracer

logger = logging.getLogger(__name__)

def expand_terms(tokens: list[str]) -> list[str]:
    """Expand bilingual content terms with their cross-language concept forms."""
    expanded: list[str] = []
    seen: set[str] = set()

    def add(term: str) -> None:
        cleaned = term.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            expanded.append(cleaned)

    for token in tokens:
        for variant in sorted(arabic_variants(token)):
            add(variant)
        canonical = canonical_concept(token)
        if canonical:
            add(canonical)
            for value in TERM_MAP.get(canonical, []):
                add(value)
    return expanded


def heuristic_plan(query: str, language: str | None = None) -> dict[str, Any]:
    language = language or detect_language(query)
    requirements = split_requirements(query)
    checks: list[dict[str, Any]] = []
    all_keywords: list[str] = []
    for index, requirement in enumerate(requirements, start=1):
        keywords = expand_terms(keyword_tokens(requirement, limit=12))
        if not keywords:
            keywords = expand_terms(keyword_tokens(query, limit=12))
        all_keywords.extend(keywords)
        checks.append(
            {
                "id": f"C{index}",
                "requirement": requirement.strip(),
                "keywords": keywords[:20],
            }
        )
    search_terms: list[str] = []
    seen: set[str] = set()
    for term in [*all_keywords, *keyword_tokens(query, limit=16)]:
        if term not in seen:
            seen.add(term)
            search_terms.append(term)
    return {
        "language": language,
        "checks": checks,
        "search_terms": search_terms[:32],
        "locale": language,
    }


def plan_query(
    query: str,
    llm: LLMClient,
    tracer: Tracer,
    *,
    language: str | None = None,
) -> tuple[dict[str, Any], dict[str, int], str]:
    """Plan with the LLM when available, otherwise deterministic heuristics."""
    language = language or detect_language(query)
    fallback = heuristic_plan(query, language)
    usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "llm_calls": 0}
    try:
        with tracer.span(
            "llm.classify_and_plan",
            as_type="generation",
            input={"query": query, "language": language},
            metadata={"model": llm.model, "provider": llm.name},
        ) as observation:
            result = llm.complete(
                planner_system(language),
                planner_user(query, language),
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
                    metadata={"node": "classify_and_plan"},
                )
        if not result.text.strip():
            return fallback, usage, "heuristic"
        payload = parse_json_response(result.text)
        if not payload:
            logger.warning("Planner returned non-JSON output; using heuristic fallback")
            return fallback, usage, "heuristic"
        payload["language"] = language
        plan = Plan.model_validate(payload)
        if not plan.checks:
            return fallback, usage, "heuristic"
        plan_dict = plan.model_dump()
        # Guarantee bilingual expansion even when the model is terse.
        expanded: list[str] = []
        seen: set[str] = set()
        for term in [*plan.search_terms, *expand_terms(plan.search_terms), *fallback["search_terms"]]:
            if term not in seen:
                seen.add(term)
                expanded.append(term)
        plan_dict["search_terms"] = expanded[:40]
        plan_dict["locale"] = language
        for check in plan_dict["checks"]:
            check["keywords"] = expand_terms(check.get("keywords") or [])
        return plan_dict, usage, "llm"
    except (LLMError, ValidationError, ValueError, TypeError) as exc:
        logger.warning("LLM planner failed (%s); using heuristic fallback", exc)
        return fallback, usage, "heuristic"
