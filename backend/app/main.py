from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes_compliance import router as compliance_router
from app.api.routes_documents import router as documents_router
from app.api.routes_health import router as health_router
from app.config import Settings, get_settings
from app.logging import RequestContextMiddleware, configure_logging
from app.parsing.base import ParseError
from app.runtime import Runtime
from app.services.ingestion import DocumentNotFound, PageNotFound, UploadTooLarge

logger = logging.getLogger(__name__)


def _error(status: int, code: str, message: str, hint: str | None = None) -> JSONResponse:
    detail: dict[str, str] = {"code": code, "message": message}
    if hint:
        detail["hint"] = hint
    return JSONResponse(status_code=status, content={"detail": detail})


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    runtime = Runtime(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        runtime.ensure_initialized()
        try:
            yield
        finally:
            runtime.close()

    app = FastAPI(
        title=settings.app_name,
        description=(
            "Bilingual Arabic/English document ingestion, hybrid retrieval, and grounded "
            "compliance verification with LangGraph."
        ),
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.runtime = runtime
    app.add_middleware(
        RequestContextMiddleware,
        header_name=settings.request_id_header,
        trace_header=settings.trace_id_header,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[
            "X-Request-Id",
            "X-Trace-Id",
            "X-Evaluation-Id",
            "X-Thread-Id",
            "X-Response-Time-Ms",
        ],
    )

    app.include_router(health_router)
    app.include_router(documents_router, prefix=settings.api_prefix)
    app.include_router(compliance_router, prefix=settings.api_prefix)

    @app.exception_handler(DocumentNotFound)
    async def _document_not_found(_request: Request, exc: DocumentNotFound) -> JSONResponse:
        return _error(404, "document_not_found", str(exc))

    @app.exception_handler(PageNotFound)
    async def _page_not_found(_request: Request, exc: PageNotFound) -> JSONResponse:
        return _error(404, "page_not_found", str(exc))

    @app.exception_handler(UploadTooLarge)
    async def _upload_too_large(_request: Request, exc: UploadTooLarge) -> JSONResponse:
        return _error(413, "upload_too_large", str(exc))

    @app.exception_handler(ParseError)
    async def _parse_error(_request: Request, exc: ParseError) -> JSONResponse:
        return _error(
            422,
            "document_parse_failed",
            str(exc),
            hint="Verify the file is text-based, or enable OCR and install its engine.",
        )

    @app.get("/", include_in_schema=False)
    def root() -> dict:
        return {
            "service": settings.app_name,
            "version": "1.0.0",
            "docs": "/docs",
            "health": "/health",
            "api": settings.api_prefix,
        }

    return app


app = create_app()
