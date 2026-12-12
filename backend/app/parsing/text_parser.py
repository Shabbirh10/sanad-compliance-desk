from __future__ import annotations

import re
from pathlib import Path

from app.core.chunking import is_heading_text
from app.core.language import detect_language
from app.parsing.base import Block, ParsedDocument, ParsedPage, ParseError

PAGE_TARGET_CHARS = 3200
_MD_HEADING = re.compile(r"^(#{1,6})\s+(.+)$")


def _blocks_from_text(text: str, page_number: int) -> list[Block]:
    blocks: list[Block] = []
    for paragraph in re.split(r"\n\s*\n", text):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        md_match = _MD_HEADING.match(paragraph.split("\n")[0])
        if md_match:
            heading = md_match.group(2).strip()
            blocks.append(Block(text=heading, page=page_number, kind="heading", level=len(md_match.group(1))))
            remainder = "\n".join(paragraph.split("\n")[1:]).strip()
            if remainder:
                blocks.append(Block(text=remainder, page=page_number, kind="paragraph"))
            continue
        first_line = paragraph.split("\n")[0].strip()
        if "\n" in paragraph and is_heading_text(first_line):
            blocks.append(Block(text=first_line, page=page_number, kind="heading"))
            remainder = "\n".join(paragraph.split("\n")[1:]).strip()
            if remainder:
                blocks.append(Block(text=remainder, page=page_number, kind="paragraph"))
        elif "\n" not in paragraph and is_heading_text(first_line):
            blocks.append(Block(text=first_line, page=page_number, kind="heading"))
        else:
            blocks.append(Block(text=paragraph, page=page_number, kind="paragraph"))
    return blocks


def _paginate(text: str) -> list[str]:
    if "\f" in text:
        return text.split("\f")
    paragraphs = re.split(r"(\n\s*\n)", text)
    pages: list[str] = []
    current = ""
    for piece in paragraphs:
        if len(current) + len(piece) > PAGE_TARGET_CHARS and current.strip():
            pages.append(current)
            current = piece
        else:
            current += piece
    if current.strip():
        pages.append(current)
    return pages or [text]


def parse_text_file(path: Path, *, content_type: str | None = None) -> ParsedDocument:
    raw = path.read_text(encoding="utf-8", errors="replace")
    if not raw.strip():
        raise ParseError("Document contains no extractable text")
    pages: list[ParsedPage] = []
    for index, page_text in enumerate(_paginate(raw)):
        blocks = _blocks_from_text(page_text, index + 1)
        if blocks or page_text.strip():
            pages.append(ParsedPage(number=index + 1, blocks=blocks))
    language = detect_language(raw[:20000])
    return ParsedDocument(
        pages=pages,
        language=language,
        metadata={"parser": "text", "content_type": content_type, "page_estimation": "\f" not in raw},
    )


def parse_docx(path: Path) -> ParsedDocument:
    try:
        from docx import Document
    except Exception as exc:  # pragma: no cover - optional
        raise ParseError("python-docx is required to parse DOCX files") from exc
    doc = Document(str(path))
    items: list[tuple[str, str | None]] = []
    try:
        for item in doc.iter_inner_content():
            if hasattr(item, "text") and hasattr(item, "style"):
                style = getattr(getattr(item, "style", None), "name", "") or ""
                items.append((item.text.strip(), style))
            elif hasattr(item, "rows"):
                rows = []
                for row in item.rows:
                    rows.append([cell.text.strip().replace("\n", " ") for cell in row.cells])
                if rows:
                    items.append(("\n".join(" | ".join(row) for row in rows), "__table__"))
    except Exception:
        for paragraph in doc.paragraphs:
            items.append((paragraph.text.strip(), paragraph.style.name if paragraph.style else None))
        for table in doc.tables:
            rows = [[cell.text.strip() for cell in row.cells] for row in table.rows]
            if rows:
                items.append(("\n".join(" | ".join(row) for row in rows), "__table__"))

    pages: list[ParsedPage] = []
    current_page = 1
    current_blocks: list[Block] = []
    current_chars = 0
    for text, style in items:
        if not text:
            continue
        if current_chars + len(text) > PAGE_TARGET_CHARS and current_blocks:
            pages.append(ParsedPage(number=current_page, blocks=current_blocks))
            current_page += 1
            current_blocks = []
            current_chars = 0
        if style == "__table__":
            rows = [row.split(" | ") for row in text.split("\n")]
            current_blocks.append(Block(text=text, page=current_page, kind="table", table=rows))
        elif style and style.lower().startswith("heading"):
            level_digits = "".join(char for char in style if char.isdigit())
            current_blocks.append(
                Block(text=text, page=current_page, kind="heading", level=int(level_digits) if level_digits else 1)
            )
        else:
            current_blocks.append(Block(text=text, page=current_page, kind="paragraph"))
        current_chars += len(text)
    if current_blocks:
        pages.append(ParsedPage(number=current_page, blocks=current_blocks))
    if not pages:
        raise ParseError("DOCX contains no extractable text")
    language = detect_language("\n".join(page.text for page in pages)[:20000])
    return ParsedDocument(
        pages=pages,
        language=language,
        metadata={"parser": "docx", "page_estimation": True},
    )
