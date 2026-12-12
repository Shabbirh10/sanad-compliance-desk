from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Block:
    text: str
    page: int
    bbox: list[float] | None = None
    kind: str = "paragraph"  # paragraph | heading | table | list
    level: int | None = None
    table: list[list[str]] | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ParsedPage:
    number: int
    width: float = 0.0
    height: float = 0.0
    blocks: list[Block] = field(default_factory=list)
    ocr_used: bool = False

    @property
    def text(self) -> str:
        return "\n".join(block.text for block in self.blocks if block.text).strip()


@dataclass
class ParsedDocument:
    pages: list[ParsedPage]
    language: str = "en"
    metadata: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    @property
    def page_count(self) -> int:
        return len(self.pages)

    @property
    def text(self) -> str:
        return "\n\n".join(page.text for page in self.pages if page.text).strip()


class ParseError(Exception):
    """Raised when a document cannot be parsed."""


class UnsupportedDocumentType(ParseError):
    """Raised for unsupported uploads."""
