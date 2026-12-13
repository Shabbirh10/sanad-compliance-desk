from __future__ import annotations

from html import escape
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Path as PathParam, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse, HTMLResponse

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


@router.get("/{doc_id}/preview", response_class=HTMLResponse)
def preview_docx(request: Request, doc_id: str) -> HTMLResponse:
    """Render a DOCX as a readable, self-contained HTML document for the viewer."""
    runtime = get_runtime(request)
    path, _document = runtime.ingestion.source_file(doc_id)
    if path.suffix.lower() != ".docx":
        raise HTTPException(status_code=415, detail="Formatted preview is only available for DOCX files")
    try:
        from docx import Document

        doc = Document(str(path))
    except Exception as exc:
        raise HTTPException(status_code=422, detail="Unable to read this DOCX file") from exc

    parts = []
    for item in doc.iter_inner_content():
        if hasattr(item, "text") and hasattr(item, "style"):
            value = escape(item.text).replace("\n", "<br>")
            if not value.strip():
                continue
            style_name = getattr(getattr(item, "style", None), "name", "") or ""
            heading_level = "".join(char for char in style_name if char.isdigit()) if style_name.lower().startswith("heading") else ""
            tag = f"h{min(int(heading_level or 1), 6)}" if style_name.lower().startswith("heading") else "p"
            parts.append(f"<{tag}>{value}</{tag}>")
        elif hasattr(item, "rows"):
            rows = []
            for row in item.rows:
                cells = "".join(f"<td>{escape(cell.text).replace(chr(10), '<br>')}</td>" for cell in row.cells)
                rows.append(f"<tr>{cells}</tr>")
            if rows:
                parts.append(f"<table>{''.join(rows)}</table>")

    title = escape(_document.get("filename") or path.name)
    html = f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><style>
*{{box-sizing:border-box}} body{{margin:0;background:#f3f1eb;color:#262923;font:16px/1.65 Georgia,serif}}
main{{max-width:850px;min-height:100vh;margin:24px auto;padding:64px 72px;background:white;box-shadow:0 2px 16px #25281f18}}
h1,h2,h3,h4,h5,h6{{font-family:Arial,sans-serif;line-height:1.3;margin:1.5em 0 .5em}} h1{{font-size:1.8em}} p{{margin:.45em 0;white-space:pre-wrap}}
table{{width:100%;border-collapse:collapse;margin:1.2em 0;font:14px/1.5 Arial,sans-serif}} td{{border:1px solid #c9cbc5;padding:8px;vertical-align:top}}
@media(max-width:650px){{main{{margin:0;padding:32px 24px}}}}
</style></head><body><main>{''.join(parts)}</main></body></html>"""
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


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
