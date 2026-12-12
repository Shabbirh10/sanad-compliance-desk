from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

router = APIRouter(tags=["health"])


@router.get("/health")
def health(request: Request) -> JSONResponse:
    runtime = request.app.state.runtime
    payload = runtime.health()
    database_ok = bool(payload["checks"]["database"].get("ok"))
    return JSONResponse(payload, status_code=200 if database_ok else 503)
