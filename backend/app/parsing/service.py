from __future__ import annotations

import logging
from pathlib import Path

from app.config import Settings
from app.parsing.base import ParsedDocument, ParseError, UnsupportedDocumentType
from app.parsing.docling_parser import parse_with_docling
from app.parsing.pdf_parser import parse_pdf
from app.parsing.text_parser import parse_docx, parse_text_file

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = {".pdf", ".txt", ".md", ".markdown", ".docx"}
TEXT_EXTENSIONS = {".txt", ".md", ".markdown"}
_PDF_MAGIC = b"%PDF-"


def detect_kind(path: Path, content_type: str | None = None, header: bytes | None = None) -> str:
    suffix = path.suffix.lower()
    if header and header.startswith(_PDF_MAGIC):
        return "pdf"
    if content_type == "application/pdf" or suffix == ".pdf":
        return "pdf"
    if suffix == ".docx" or content_type in (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ):
        return "docx"
    if suffix in TEXT_EXTENSIONS or (content_type or "").startswith("text/"):
        return "text"
    raise UnsupportedDocumentType(f"Unsupported document type: {suffix or content_type or 'unknown'}")


def parse_document(path: Path, settings: Settings, content_type: str | None = None) -> ParsedDocument:
    header = b""
    try:
        with path.open("rb") as handle:
            header = handle.read(8)
    except OSError as exc:
        raise ParseError(f"Unable to read uploaded file: {exc}") from exc
    kind = detect_kind(path, content_type, header)

    if kind == "pdf":
        if settings.parser == "docling":
            try:
                return parse_with_docling(path)
            except ParseError as exc:
                logger.warning("Docling failed, falling back to PyMuPDF: %s", exc)
        return parse_pdf(
            path,
            ocr_enabled=settings.ocr_enabled,
            ocr_engine=settings.ocr_engine,
            ocr_min_chars=settings.ocr_min_chars,
            ocr_dpi=settings.ocr_dpi,
        )
    if kind == "docx":
        return parse_docx(path)
    return parse_text_file(path, content_type=content_type)
