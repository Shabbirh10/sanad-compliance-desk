from __future__ import annotations

from fastapi import HTTPException, Request

from app.runtime import Runtime


def get_runtime(request: Request) -> Runtime:
    runtime: Runtime = request.app.state.runtime
    try:
        return runtime.require()
    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "service_unavailable",
                "message": "The agent runtime is not ready.",
                "hint": str(exc),
            },
        ) from exc


def get_trace_id(request: Request) -> str:
    return getattr(request.state, "trace_id", "")
