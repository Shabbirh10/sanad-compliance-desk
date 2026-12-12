from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import Settings
from app.core.chunking import BilingualChunker
from app.core.language import detect_language
from app.core.text import normalize_arabic
from app.db.base import Store
from app.embeddings.base import Embedder
from app.observability.tracing import Tracer
from app.parsing.base import ParsedDocument, ParseError
from app.parsing.pdf_parser import render_pdf_page
from app.parsing.service import parse_document

logger = logging.getLogger(__name__)


class UploadTooLarge(ValueError):
    pass


class DocumentNotFound(LookupError):
    pass


class PageNotFound(LookupError):
    pass


def iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat()
    return str(value)


def document_summary(document: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": document["id"],
        "filename": document["filename"],
        "content_type": document.get("content_type"),
        "language": document.get("language") or "en",
        "page_count": int(document.get("page_count") or 0),
        "chunk_count": int(document.get("chunk_count") or 0),
        "status": document.get("status") or "ingested",
        "created_at": iso(document.get("created_at")),
        "metadata": document.get("doc_metadata") or {},
    }


class IngestionService:
    def __init__(self, settings: Settings, store: Store, embedder: Embedder, tracer: Tracer):
        self.settings = settings
        self.store = store
        self.embedder = embedder
        self.tracer = tracer
        self._parsed_cache: dict[str, tuple[float, ParsedDocument]] = {}

    # ------------------------------------------------------------------- ingest
    def ingest_upload(self, filename: str, data: bytes, content_type: str | None = None) -> dict[str, Any]:
        settings = self.settings
        if len(data) > settings.max_upload_mb * 1024 * 1024:
            raise UploadTooLarge(
                f"Upload exceeds the {settings.max_upload_mb} MB limit. Increase MAX_UPLOAD_MB if needed."
            )
        if not data:
            raise ParseError("Uploaded file is empty")
        safe_name = Path(filename or "upload").name
        suffix = Path(safe_name).suffix.lower()
        if suffix not in {".pdf", ".txt", ".md", ".markdown", ".docx"}:
            raise ParseError(
                "Unsupported file extension. Supported: .pdf, .txt, .md, .markdown, .docx"
            )
        digest = hashlib.sha256(data).hexdigest()
        existing = self.store.find_document_by_sha(digest)
        if existing:
            return {
                "document": document_summary(existing),
                "deduplicated": True,
                "warnings": [],
            }

        doc_id = str(uuid.uuid4())
        settings.ensure_dirs()
        storage_path = settings.uploads_dir / f"{doc_id}{suffix}"
        storage_path.write_bytes(data)
        try:
            with self.tracer.span(
                "ingest.parse", input={"filename": safe_name, "bytes": len(data)}
            ):
                parsed = parse_document(storage_path, settings, content_type=content_type)
            if not parsed.text.strip():
                raise ParseError(
                    "No extractable text found. Enable OCR or upload a text-based PDF."
                )
            chunker = BilingualChunker(
                target_chars=settings.chunk_target_chars,
                max_chars=settings.chunk_max_chars,
                overlap_chars=settings.chunk_overlap_chars,
            )
            with self.tracer.span("ingest.chunk", input={"pages": parsed.page_count}):
                drafts = chunker.chunk(parsed)
            if not drafts:
                raise ParseError("Document text could not be chunked into evidence segments")

            with self.tracer.span("ingest.embed", input={"chunks": len(drafts)}):
                vectors: list[list[float]] = []
                batch_size = max(1, settings.embedding_batch_size)
                for start in range(0, len(drafts), batch_size):
                    batch = drafts[start : start + batch_size]
                    vectors.extend(self.embedder.embed_documents([draft.text for draft in batch]))
            if len(vectors) != len(drafts):
                raise RuntimeError("Embedding count does not match chunk count")

            language = parsed.language or detect_language(parsed.text[:20000])
            document = {
                "id": doc_id,
                "filename": safe_name,
                "content_type": content_type,
                "sha256": digest,
                "language": language,
                "page_count": parsed.page_count,
                "chunk_count": len(drafts),
                "status": "processing",
                "storage_path": str(storage_path),
                "doc_metadata": {
                    **parsed.metadata,
                    "warnings": parsed.warnings,
                    "chunking": {
                        "target_chars": settings.chunk_target_chars,
                        "max_chars": settings.chunk_max_chars,
                        "overlap_chars": settings.chunk_overlap_chars,
                    },
                    "embedding": {"provider": self.embedder.name, "dim": self.embedder.dim},
                },
            }
            self.store.create_document(document)

            chunks: list[dict[str, Any]] = []
            for draft, vector in zip(drafts, vectors):
                chunks.append(
                    {
                        "id": str(uuid.uuid4()),
                        "doc_id": doc_id,
                        "ordinal": draft.ordinal,
                        "page": draft.page,
                        "section": draft.section,
                        "clause": draft.clause,
                        "text": draft.text,
                        "normalized_text": normalize_arabic(draft.text),
                        "language": draft.language,
                        "token_count": draft.token_count,
                        "bbox": draft.bbox,
                        "anchors": draft.anchors,
                        "is_table": draft.is_table,
                        "table_data": draft.table_data,
                        "embedding": vector,
                        "embedding_json": json.dumps(vector),
                        "doc_metadata": draft.metadata,
                    }
                )
            self.store.insert_chunks(chunks)
            self.store.update_document(
                doc_id,
                {
                    "status": "ingested",
                    "language": language,
                    "page_count": parsed.page_count,
                    "chunk_count": len(chunks),
                },
            )
            stored = self.store.get_document(doc_id) or {**document, "status": "ingested"}
            logger.info(
                "Ingested document %s (%s pages, %s chunks, lang=%s)",
                doc_id, parsed.page_count, len(chunks), language,
            )
            return {
                "document": document_summary(stored),
                "deduplicated": False,
                "warnings": parsed.warnings,
            }
        except Exception:
            try:
                self.store.delete_document(doc_id)
            except Exception:
                pass
            storage_path.unlink(missing_ok=True)
            raise

    # ------------------------------------------------------------------ listing
    def list_documents(self, limit: int = 50, offset: int = 0) -> dict[str, Any]:
        documents, total = self.store.list_documents(limit=limit, offset=offset)
        return {
            "items": [document_summary(document) for document in documents],
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    def get_document(self, doc_id: str) -> dict[str, Any]:
        document = self.store.get_document(doc_id)
        if not document:
            raise DocumentNotFound(f"Document {doc_id} not found")
        chunks = self.store.get_chunks(doc_id)
        return {
            "document": document_summary(document),
            "chunks": [
                {
                    "id": chunk["id"],
                    "doc_id": chunk["doc_id"],
                    "ordinal": chunk["ordinal"],
                    "page": chunk["page"],
                    "section": chunk.get("section"),
                    "clause": chunk.get("clause"),
                    "text": chunk["text"],
                    "language": chunk.get("language") or "en",
                    "token_count": chunk.get("token_count") or 0,
                    "bbox": chunk.get("bbox"),
                    "anchors": chunk.get("anchors") or [],
                    "is_table": bool(chunk.get("is_table")),
                    "table_data": chunk.get("table_data"),
                }
                for chunk in chunks
            ],
        }

    # -------------------------------------------------------------------- pages
    def _source_path(self, doc_id: str) -> tuple[dict[str, Any], Path]:
        document = self.store.get_document(doc_id)
        if not document:
            raise DocumentNotFound(f"Document {doc_id} not found")
        raw_path = document.get("storage_path")
        if not raw_path:
            raise PageNotFound("Source file is not available for this document")
        path = Path(raw_path)
        if not path.exists():
            raise PageNotFound("Source file has been removed from storage")
        return document, path

    def _parse_source(self, doc_id: str, path: Path) -> ParsedDocument:
        mtime = path.stat().st_mtime
        cached = self._parsed_cache.get(doc_id)
        if cached and cached[0] == mtime:
            return cached[1]
        parsed = parse_document(path, self.settings, content_type=None)
        self._parsed_cache[doc_id] = (mtime, parsed)
        return parsed

    def get_page(self, doc_id: str, page_number: int) -> dict[str, Any]:
        document, path = self._source_path(doc_id)
        if path.suffix.lower() != ".pdf":
            chunks = [chunk for chunk in self.store.get_chunks(doc_id) if chunk["page"] == page_number]
            if not chunks:
                raise PageNotFound(f"Page {page_number} not found")
            return {
                "doc_id": doc_id,
                "page": page_number,
                "width": 0.0,
                "height": 0.0,
                "ocr_used": False,
                "blocks": [
                    {"text": chunk["text"], "bbox": chunk.get("bbox"), "kind": "paragraph", "clause": chunk.get("clause")}
                    for chunk in chunks
                ],
                "chunk_ids": [chunk["id"] for chunk in chunks],
            }
        parsed = self._parse_source(doc_id, path)
        page = next((item for item in parsed.pages if item.number == page_number), None)
        if page is None:
            raise PageNotFound(f"Page {page_number} not found in document")
        chunk_ids = [chunk["id"] for chunk in self.store.get_chunks(doc_id) if chunk["page"] == page_number]
        return {
            "doc_id": doc_id,
            "page": page.number,
            "width": page.width,
            "height": page.height,
            "ocr_used": page.ocr_used,
            "blocks": [
                {
                    "text": block.text,
                    "bbox": block.bbox,
                    "kind": block.kind,
                    "clause": None,
                }
                for block in page.blocks
            ],
            "chunk_ids": chunk_ids,
        }

    def page_image(self, doc_id: str, page_number: int, dpi: int = 144) -> bytes:
        _document, path = self._source_path(doc_id)
        if path.suffix.lower() != ".pdf":
            raise PageNotFound("Page images are only available for PDF sources")
        cache_dir = self.settings.data_dir / "page_cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        cache_path = cache_dir / f"{doc_id}-{page_number}-{dpi}.png"
        if cache_path.exists():
            return cache_path.read_bytes()
        png = render_pdf_page(path, page_number, dpi=dpi)
        cache_path.write_bytes(png)
        return png

    def source_file(self, doc_id: str) -> tuple[Path, dict[str, Any]]:
        document, path = self._source_path(doc_id)
        return path, document
