from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Path as PathParam, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse

from app.api.deps import get_runtime
from app.llm.schemas import (
    DocumentDetail,
    DocumentListResponse,
    IngestResponse,
    PageResponse,
)
from app.services.ingestion import UploadTooLarge

router = APIRouter(prefix="/documents", tags=["documents"])

_MEDIA_TYPES = {
    ".pdf": "application/pdf",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".markdown": "text/markdown; charset=utf-8",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


@router.post("/ingest", response_model=IngestResponse, status_code=201)
def ingest_document(request: Request, file: UploadFile = File(...)) -> IngestResponse:
    runtime = get_runtime(request)
    settings = runtime.settings
    max_bytes = settings.max_upload_mb * 1024 * 1024
    data = file.file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise UploadTooLarge(
            f"Upload exceeds the {settings.max_upload_mb} MB limit. Increase MAX_UPLOAD_MB if needed."
        )
    result = runtime.ingestion.ingest_upload(
        file.filename or "upload", data, content_type=file.content_type
    )
    return IngestResponse.model_validate(result)


@router.get("", response_model=DocumentListResponse)
def list_documents(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> DocumentListResponse:
    runtime = get_runtime(request)
    payload = runtime.ingestion.list_documents(limit=limit, offset=offset)
    return DocumentListResponse.model_validate(payload)


@router.get("/{doc_id}", response_model=DocumentDetail)
def get_document(request: Request, doc_id: str) -> DocumentDetail:
    runtime = get_runtime(request)
    return DocumentDetail.model_validate(runtime.ingestion.get_document(doc_id))


@router.get("/{doc_id}/pages/{page}", response_model=PageResponse)
def get_page(
    request: Request,
    doc_id: str,
    page: int = PathParam(ge=1),
) -> PageResponse:
    runtime = get_runtime(request)
    return PageResponse.model_validate(runtime.ingestion.get_page(doc_id, page))


@router.get("/{doc_id}/pages/{page}/image")
def get_page_image(
    request: Request,
    doc_id: str,
    page: int = PathParam(ge=1),
    dpi: int = Query(default=144, ge=72, le=300),
) -> Response:
    runtime = get_runtime(request)
    png = runtime.ingestion.page_image(doc_id, page, dpi=dpi)
    return Response(
        content=png,
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=3600"},
    )


@router.get("/{doc_id}/file")
def get_source_file(request: Request, doc_id: str) -> FileResponse:
    runtime = get_runtime(request)
    path, document = runtime.ingestion.source_file(doc_id)
    suffix = Path(path).suffix.lower()
    if suffix not in _MEDIA_TYPES:
        raise HTTPException(status_code=415, detail="Preview is not available for this file type")
    return FileResponse(
        path,
        media_type=_MEDIA_TYPES[suffix],
        filename=document.get("filename") or path.name,
        content_disposition_type="inline",
    )
