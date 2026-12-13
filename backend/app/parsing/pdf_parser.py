from __future__ import annotations

import logging
import unicodedata
from pathlib import Path
from statistics import median
from typing import Any

from app.core.chunking import is_heading_text
from app.core.language import detect_language
from app.parsing.base import Block, ParsedDocument, ParsedPage, ParseError
from app.parsing.ocr import ocr_image

logger = logging.getLogger(__name__)


def _display_text(text: str) -> str:
    """Fold PDF presentation forms to standard Unicode for clean display.

    Arabic PDFs often embed contextual glyphs (U+FE70..U+FEFF). NFKC keeps the
    meaning and reading order while making quotes copyable and searchable.
    """
    return unicodedata.normalize("NFKC", text)


def _table_bboxes(page: Any) -> list[tuple[list[float], list[list[str]]]]:
    tables: list[tuple[list[float], list[list[str]]]] = []
    finder = None
    try:
        finder = page.find_tables()
    except Exception:
        return tables
    for table in getattr(finder, "tables", []) or []:
        try:
            rows = table.extract() or []
        except Exception:
            continue
        cleaned: list[list[str]] = []
        for row in rows:
            cleaned_row = [
                _display_text(str(cell)).strip() if cell is not None else "" for cell in row
            ]
            if any(cleaned_row):
                cleaned.append(cleaned_row)
        if cleaned:
            tables.append(([float(value) for value in table.bbox], cleaned))
    return tables


def _center_inside(bbox: list[float], container: list[float]) -> bool:
    cx = (bbox[0] + bbox[2]) / 2
    cy = (bbox[1] + bbox[3]) / 2
    return container[0] <= cx <= container[2] and container[1] <= cy <= container[3]


def _page_blocks(page: Any) -> tuple[list[Block], list[tuple[list[float], list[list[str]]]]]:
    data = page.get_text("dict")
    raw_blocks: list[tuple[str, list[float], float, bool]] = []
    sizes: list[float] = []
    for raw in data.get("blocks", []):
        if raw.get("type", 0) != 0:
            continue
        lines: list[str] = []
        block_sizes: list[float] = []
        bold_flags: list[bool] = []
        for line in raw.get("lines", []):
            span_texts: list[str] = []
            for span in line.get("spans", []):
                text = span.get("text", "")
                if text.strip():
                    span_texts.append(text)
                    block_sizes.append(float(span.get("size", 0)))
                    bold_flags.append(bool(int(span.get("flags", 0)) & 16) or "bold" in str(span.get("font", "")).lower())
            if span_texts:
                lines.append(_display_text("".join(span_texts)).strip())
        text = "\n".join(line for line in lines if line).strip()
        if not text:
            continue
        bbox = [float(value) for value in raw.get("bbox", [0, 0, 0, 0])]
        size = median(block_sizes) if block_sizes else 0.0
        bold = sum(bold_flags) > max(len(bold_flags) // 2, 0) if bold_flags else False
        sizes.extend(block_sizes)
        raw_blocks.append((text, bbox, size, bold))
    body_size = median(sizes) if sizes else 11.0
    tables = _table_bboxes(page)
    blocks: list[Block] = []
    for text, bbox, size, bold in raw_blocks:
        if any(_center_inside(bbox, table_bbox) for table_bbox, _ in tables):
            continue
        likely_heading = (
            is_heading_text(text)
            or (bold and len(text) < 140)
            or (body_size > 0 and size >= body_size + 1.6 and len(text) < 160)
            or (len(text) < 80 and text.isupper())
        )
        blocks.append(
            Block(
                text=text,
                page=page.number + 1,
                bbox=bbox,
                kind="heading" if likely_heading else "paragraph",
                metadata={"font_size": round(size, 2), "bold": bold},
            )
        )
    for table_bbox, rows in tables:
        blocks.append(
            Block(
                text="\n".join(" | ".join(row) for row in rows),
                page=page.number + 1,
                bbox=table_bbox,
                kind="table",
                table=rows,
            )
        )
    # Restore reading order; tables tend to sit after surrounding prose.
    blocks.sort(key=lambda block: (block.bbox[1] if block.bbox else 0, block.bbox[0] if block.bbox else 0))
    return blocks, tables


def _ocr_page(page: Any, dpi: int, engine: str) -> tuple[str, str] | None:
    try:
        from PIL import Image
        import io
    except Exception:
        return None
    try:
        pixmap = page.get_pixmap(dpi=dpi, alpha=False)
        image = Image.open(io.BytesIO(pixmap.tobytes("png")))
        result = ocr_image(image, engine=engine)
        if result and result.text.strip():
            return result.text.strip(), result.engine
    except Exception as exc:
        logger.warning("OCR render failed on page %s: %s", page.number + 1, exc)
    return None


def parse_pdf(
    path: Path,
    *,
    ocr_enabled: bool = True,
    ocr_engine: str = "auto",
    ocr_min_chars: int = 40,
    ocr_dpi: int = 300,
) -> ParsedDocument:
    try:
        import pymupdf as fitz  # type: ignore
    except Exception as exc:  # pragma: no cover - dependency is required in prod
        raise ParseError("PyMuPDF (pymupdf) is required to parse PDFs") from exc

    try:
        doc = fitz.open(str(path))
    except Exception as exc:
        raise ParseError(f"Unable to open PDF: {exc}") from exc

    pages: list[ParsedPage] = []
    warnings: list[str] = []
    ocr_pages: list[int] = []
    try:
        for index in range(doc.page_count):
            page = doc.load_page(index)
            blocks, _ = _page_blocks(page)
            page_obj = ParsedPage(
                number=index + 1,
                width=float(page.rect.width),
                height=float(page.rect.height),
                blocks=blocks,
            )
            text_length = len("".join(block.text for block in blocks))
            if ocr_enabled and text_length < ocr_min_chars:
                result = _ocr_page(page, ocr_dpi, ocr_engine)
                if result:
                    ocr_text, engine_used = result
                    page_obj.blocks = [
                        Block(
                            text=_display_text(ocr_text),
                            page=index + 1,
                            bbox=[0.0, 0.0, float(page.rect.width), float(page.rect.height)],
                            kind="paragraph",
                            metadata={"ocr": True, "engine": engine_used},
                        )
                    ]
                    page_obj.ocr_used = True
                    ocr_pages.append(index + 1)
                elif text_length == 0:
                    warnings.append(f"Page {index + 1} has no extractable text and OCR is unavailable.")
            pages.append(page_obj)
    finally:
        metadata = dict(doc.metadata or {})
        doc.close()

    text_sample = "\n".join(page.text for page in pages)[:20000]
    language = detect_language(text_sample)
    return ParsedDocument(
        pages=pages,
        language=language,
        metadata={
            "parser": "pymupdf",
            "title": metadata.get("title"),
            "author": metadata.get("author"),
            "ocr_pages": ocr_pages,
        },
        warnings=warnings,
    )


def render_pdf_page(path: Path, page_number: int, dpi: int = 144) -> bytes:
    try:
        import pymupdf as fitz  # type: ignore
    except Exception as exc:  # pragma: no cover
        raise ParseError("PyMuPDF (pymupdf) is required to render PDF pages") from exc
    doc = fitz.open(str(path))
    try:
        if page_number < 1 or page_number > doc.page_count:
            raise ParseError(f"Page {page_number} is outside this document")
        page = doc.load_page(page_number - 1)
        pixmap = page.get_pixmap(dpi=dpi, alpha=False)
        return pixmap.tobytes("png")
    finally:
        doc.close()


def page_dimensions(path: Path) -> dict[int, tuple[float, float]]:
    try:
        import pymupdf as fitz  # type: ignore
    except Exception:
        return {}
    try:
        doc = fitz.open(str(path))
        try:
            return {
                index + 1: (float(doc.load_page(index).rect.width), float(doc.load_page(index).rect.height))
                for index in range(doc.page_count)
            }
        finally:
            doc.close()
    except Exception:
        return {}
