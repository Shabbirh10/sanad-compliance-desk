from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response

from app.api.deps import get_runtime, get_trace_id
from app.llm.schemas import ComplianceRequest, ComplianceResponse

router = APIRouter(prefix="/compliance", tags=["compliance"])


@router.post("/evaluate", response_model=ComplianceResponse)
def evaluate_compliance(
    request: Request,
    payload: ComplianceRequest,
    response: Response,
) -> ComplianceResponse:
    runtime = get_runtime(request)
    result = runtime.compliance.evaluate(
        payload.query,
        doc_ids=payload.doc_ids,
        thread_id=payload.thread_id,
        trace_id=get_trace_id(request),
    )
    response.headers["X-Evaluation-Id"] = result.evaluation_id
    response.headers["X-Thread-Id"] = result.thread_id
    if not payload.include_trace:
        return result.model_copy(update={"retrieval_trace": {}})
    return result


@router.get("/evaluations/{evaluation_id}")
def get_evaluation(request: Request, evaluation_id: str) -> dict:
    runtime = get_runtime(request)
    evaluation = runtime.store.get_evaluation(evaluation_id)
    if not evaluation:
        raise HTTPException(status_code=404, detail="Evaluation not found")
    return evaluation
