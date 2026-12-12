from __future__ import annotations

import logging
import tempfile
from pathlib import Path

from app.parsing.base import ParsedDocument, ParseError
from app.parsing.text_parser import parse_text_file

logger = logging.getLogger(__name__)


def parse_with_docling(path: Path) -> ParsedDocument:
    """Optional Docling adapter. Falls back to PyMuPDF on failure.

    Docling output is markdown; PDF page numbers are approximated by page
    separators when available. Bounding boxes are only provided by the
    PyMuPDF parser, which remains the default.
    """
    try:
        from docling.document_converter import DocumentConverter  # type: ignore
    except Exception as exc:
        raise ParseError("Docling is not installed (install the 'ml' extra)") from exc

    try:
        converter = DocumentConverter()
        result = converter.convert(str(path))
        markdown = result.document.export_to_markdown()
    except Exception as exc:
        raise ParseError(f"Docling conversion failed: {exc}") from exc

    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as handle:
        handle.write(markdown)
        temp_path = Path(handle.name)
    try:
        parsed = parse_text_file(temp_path, content_type="text/markdown")
    finally:
        temp_path.unlink(missing_ok=True)
    parsed.metadata["parser"] = "docling"
    parsed.metadata["page_estimation"] = True
    return parsed
