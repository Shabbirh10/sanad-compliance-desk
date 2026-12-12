from __future__ import annotations

import logging
import time
import uuid
from typing import Any

from app.agent.graph import ComplianceAgent
from app.config import Settings
from app.core.language import direction_for_language
from app.db.base import Store
from app.llm.schemas import (
    Citation,
    ComplianceResponse,
    Finding,
    GroundingReport,
    TokenUsage,
)
from app.services.ingestion import DocumentNotFound
from app.observability.tracing import Tracer

logger = logging.getLogger(__name__)


class ComplianceService:
    def __init__(
        self,
        settings: Settings,
        store: Store,
        agent: ComplianceAgent,
        tracer: Tracer,
    ):
        self.settings = settings
        self.store = store
        self.agent = agent
        self.tracer = tracer

    def evaluate(
        self,
        query: str,
        *,
        doc_ids: list[str] | None = None,
        thread_id: str | None = None,
        trace_id: str | None = None,
    ) -> ComplianceResponse:
        doc_ids = [doc_id for doc_id in (doc_ids or []) if doc_id] or None
        if doc_ids:
            for doc_id in doc_ids:
                if not self.store.get_document(doc_id):
                    raise DocumentNotFound(f"Document {doc_id} not found")
        thread = thread_id or f"thr_{uuid.uuid4().hex}"
        started = time.perf_counter()
        with self.tracer.span(
            "compliance.evaluate",
            input={"query": query, "doc_ids": doc_ids, "thread_id": thread},
        ) as observation:
            state = self.agent.run(
                query,
                doc_ids=doc_ids,
                thread_id=thread,
                trace_id=trace_id,
            )
            if observation is not None:
                try:
                    observation.update(output={"status": state.get("status")})
                except Exception:
                    pass
        elapsed_ms = int((time.perf_counter() - started) * 1000)

        language = state.get("language") or "en"
        findings = [Finding.model_validate(finding) for finding in state.get("findings") or []]
        citations = [Citation.model_validate(citation) for citation in state.get("citations") or []]
        grounding_payload = state.get("grounding") or {
            "verified": False,
            "status": "insufficient_evidence",
            "notes": "Workflow returned no grounding report.",
        }
        grounding = GroundingReport.model_validate(grounding_payload)
        usage_payload = state.get("token_usage") or {}
        usage = TokenUsage(
            prompt_tokens=int(usage_payload.get("prompt_tokens") or 0),
            completion_tokens=int(usage_payload.get("completion_tokens") or 0),
            total_tokens=int(usage_payload.get("total_tokens") or 0),
            llm_calls=int(usage_payload.get("llm_calls") or 0),
        )
        status = state.get("status") or grounding.status
        if status not in ("verified", "insufficient_evidence", "no_findings"):
            status = grounding.status
        trace = state.get("retrieval_trace") or {}
        if trace_id:
            trace = {**trace, "trace_id": trace_id}
        evaluation_id = str(uuid.uuid4())
        response = ComplianceResponse(
            evaluation_id=evaluation_id,
            thread_id=thread,
            query=query,
            language=language,
            direction=direction_for_language(language),
            status=status,
            summary=state.get("summary") or "",
            findings=findings,
            citations=citations,
            grounding=grounding,
            retrieval_trace=trace,
            usage=usage,
            latency_ms=elapsed_ms,
            model=state.get("model") or "offline-extractive",
        )
        try:
            self.store.save_evaluation(
                {
                    "id": evaluation_id,
                    "thread_id": thread,
                    "query": query,
                    "language": language,
                    "summary": response.summary,
                    "findings": [finding.model_dump() for finding in findings],
                    "citations": [citation.model_dump() for citation in citations],
                    "retrieval_trace": trace,
                    "token_usage": usage.model_dump(),
                    "latency_ms": elapsed_ms,
                }
            )
        except Exception as exc:  # pragma: no cover - persistence should not hide answers
            logger.warning("Failed to persist evaluation: %s", exc)
        return response
