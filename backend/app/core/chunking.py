from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.core.citations import merge_bboxes
from app.core.language import detect_language
from app.core.text import split_sentences, tokenize, truncate
from app.parsing.base import Block, ParsedDocument

_HEADING_PATTERNS = [
    re.compile(r"^(?:article|section|clause|part|chapter|annex|schedule|appendix)\s+[\divxlcdm]+[.:)\-–]?", re.I),
    re.compile(r"^(?:المادة|البند|الفصل|القسم|الملحق|الجدول|الباب)\s*[\(\[]?\s*[\d٠-٩ivxlcdm]+", re.I),
    re.compile(r"^\d+(?:\.\d+){0,4}[.)]?\s+\S"),
    re.compile(r"^[ivxlcdm]+[.)]\s+\S", re.I),
]
_MD_HEADING = re.compile(r"^(#{1,6})\s+(.+)$")
_CLAUSE_RE = re.compile(
    r"^(?:article|section|clause|part|chapter|annex|schedule|appendix)\s+[\divxlcdm]+[.:)\-–]?\s*.*$|"
    r"^(?:المادة|البند|الفصل|القسم|الملحق|الجدول|الباب)\s*[\(\[]?\s*[\d٠-٩ivxlcdm]+.*$",
    re.I,
)


@dataclass
class ChunkDraft:
    text: str
    page: int
    section: str | None
    clause: str | None
    language: str
    bbox: list[float] | None
    anchors: list[dict[str, Any]]
    is_table: bool
    table_data: list[list[str]] | None
    ordinal: int
    token_count: int
    metadata: dict[str, Any] = field(default_factory=dict)


def is_heading_text(text: str, *, kind: str | None = None, level: int | None = None) -> bool:
    stripped = text.strip()
    if not stripped or len(stripped) > 180:
        return False
    if "\n" in stripped and kind != "heading":
        # A multi-line block is prose even when it starts with a numbered clause.
        return False
    if kind == "heading":
        return True
    if _MD_HEADING.match(stripped):
        return True
    if _HEADING_PATTERNS[0].match(stripped) or _HEADING_PATTERNS[1].match(stripped):
        return True
    # Numbered short lines are headings only when they do not end like prose.
    if (_HEADING_PATTERNS[2].match(stripped) or _HEADING_PATTERNS[3].match(stripped)) and not stripped.endswith((".", "؟", "!", "。")):
        return len(stripped.split()) <= 14
    if stripped.endswith(":") and len(stripped.split()) <= 12:
        return True
    return False


def _clean_heading(text: str) -> str:
    match = _MD_HEADING.match(text.strip())
    if match:
        return match.group(2).strip()
    return text.strip()


def _clause_from_heading(text: str) -> str | None:
    stripped = _clean_heading(text)
    if _CLAUSE_RE.match(stripped):
        return truncate(stripped.split("\n")[0], 120)
    return None


def _split_long_text(text: str, max_chars: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    sentences = split_sentences(text)
    pieces: list[str] = []
    buffer = ""
    for sentence in sentences:
        if len(sentence) > max_chars:
            if buffer:
                pieces.append(buffer)
                buffer = ""
            words = sentence.split()
            current = ""
            for word in words:
                if current and len(current) + len(word) + 1 > max_chars:
                    pieces.append(current)
                    current = word
                else:
                    current = f"{current} {word}".strip()
            if current:
                pieces.append(current)
            continue
        if buffer and len(buffer) + len(sentence) + 1 > max_chars:
            pieces.append(buffer)
            buffer = sentence
        else:
            buffer = f"{buffer} {sentence}".strip()
    if buffer:
        pieces.append(buffer)
    return pieces


class BilingualChunker:
    """Clause-aware, page-bounded chunker preserving citation anchors."""

    def __init__(self, target_chars: int = 700, max_chars: int = 1100, overlap_chars: int = 90):
        self.target_chars = max(target_chars, 120)
        self.max_chars = max(max_chars, self.target_chars)
        self.overlap_chars = max(0, min(overlap_chars, self.target_chars // 3))

    def chunk(self, document: ParsedDocument) -> list[ChunkDraft]:
        chunks: list[ChunkDraft] = []
        ordinal = 0
        current_section: str | None = None
        current_clause: str | None = None

        for page in document.pages:
            buffer: list[tuple[str, list[float] | None]] = []
            buffer_section: str | None = current_section
            buffer_clause: str | None = current_clause

            def flush(carry: bool = True) -> None:
                nonlocal buffer, ordinal
                if not buffer:
                    return
                text = " ".join(item[0] for item in buffer).strip()
                if not text:
                    buffer = []
                    return
                anchors: list[dict[str, Any]] = []
                for sentence, bbox in buffer:
                    if bbox and len(sentence) >= 12:
                        anchors.append({"quote": truncate(sentence, 360), "bbox": bbox})
                chunks.append(
                    ChunkDraft(
                        text=text,
                        page=page.number,
                        section=buffer_section,
                        clause=buffer_clause,
                        language=detect_language(text),
                        bbox=merge_bboxes([item[1] for item in buffer if item[1]]),
                        anchors=anchors,
                        is_table=False,
                        table_data=None,
                        ordinal=ordinal,
                        token_count=len(tokenize(text)),
                    )
                )
                ordinal += 1
                if carry and self.overlap_chars > 0:
                    tail: list[tuple[str, list[float] | None]] = []
                    length = 0
                    for sentence, bbox in reversed(buffer):
                        if length + len(sentence) > self.overlap_chars:
                            break
                        tail.insert(0, (sentence, bbox))
                        length += len(sentence)
                    buffer = tail
                else:
                    buffer = []

            def set_section(heading: str) -> None:
                nonlocal current_section, current_clause, buffer_section, buffer_clause
                flush(carry=False)
                current_section = _clean_heading(heading)
                clause = _clause_from_heading(heading)
                if clause:
                    current_clause = clause
                buffer_section = current_section
                buffer_clause = current_clause

            for block in page.blocks:
                text = (block.text or "").strip()
                if block.table:
                    flush(carry=False)
                    table_text = self._format_table(block.table)
                    chunks.append(
                        ChunkDraft(
                            text=table_text,
                            page=page.number,
                            section=buffer_section,
                            clause=buffer_clause,
                            language=detect_language(table_text),
                            bbox=block.bbox,
                            anchors=[{"quote": truncate(table_text, 360), "bbox": block.bbox}]
                            if block.bbox
                            else [],
                            is_table=True,
                            table_data=block.table,
                            ordinal=ordinal,
                            token_count=len(tokenize(table_text)),
                            metadata={"table_rows": len(block.table)},
                        )
                    )
                    ordinal += 1
                    continue
                if not text:
                    continue
                if is_heading_text(text, kind=block.kind, level=block.level):
                    set_section(text)
                    # Include the heading in the following evidence chunk.
                    buffer.append((truncate(_clean_heading(text), 200), block.bbox))
                    continue
                buffer_section = buffer_section or current_section
                buffer_clause = buffer_clause or current_clause
                for piece in _split_long_text(text, self.max_chars):
                    for sentence in split_sentences(piece):
                        sentence = sentence.strip()
                        if not sentence:
                            continue
                        prospective = sum(len(item[0]) + 1 for item in buffer) + len(sentence)
                        if prospective > self.max_chars and buffer:
                            flush(carry=True)
                        buffer.append((sentence, block.bbox))
                        if sum(len(item[0]) + 1 for item in buffer) >= self.max_chars:
                            flush(carry=True)
            flush(carry=False)
            # Never let a chunk straddle pages: page metadata drives highlighting.
            current_section = current_section
        return chunks

    @staticmethod
    def _format_table(rows: list[list[str]]) -> str:
        cleaned: list[str] = []
        for row in rows:
            cells = [str(cell).strip().replace("\n", " ") for cell in row if str(cell).strip()]
            if cells:
                cleaned.append(" | ".join(cells))
        return "\n".join(cleaned)


def chunk_document(document: ParsedDocument, **kwargs: int) -> list[ChunkDraft]:
    return BilingualChunker(**kwargs).chunk(document)
