from __future__ import annotations

import json
import logging
import sys
import time
from typing import Any

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    if root.handlers:
        root.setLevel(level.upper())
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        logging.Formatter(
            fmt='{"ts":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","msg":%(message)s}',
            datefmt="%Y-%m-%dT%H:%M:%SZ",
        )
    )
    root.addHandler(handler)
    root.setLevel(level.upper())
    logging.getLogger("httpx").setLevel("WARNING")
    logging.getLogger("httpcore").setLevel("WARNING")


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attach request id, trace id and latency to every request."""

    def __init__(self, app: Any, header_name: str = "X-Request-Id", trace_header: str = "X-Trace-Id"):
        super().__init__(app)
        self.header_name = header_name
        self.trace_header = trace_header

    async def dispatch(self, request: Request, call_next: Any) -> Any:
        import uuid

        request_id = request.headers.get(self.header_name) or f"req_{uuid.uuid4().hex[:16]}"
        trace_id = request.headers.get(self.trace_header) or f"tr_{uuid.uuid4().hex[:16]}"
        request.state.request_id = request_id
        request.state.trace_id = trace_id
        started = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        response.headers[self.header_name] = request_id
        response.headers[self.trace_header] = trace_id
        response.headers["X-Response-Time-Ms"] = str(elapsed_ms)
        logging.getLogger("app.request").info(
            json.dumps(
                {
                    "request_id": request_id,
                    "trace_id": trace_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "latency_ms": elapsed_ms,
                }
            )
        )
        return response
