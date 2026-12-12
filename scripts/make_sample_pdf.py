#!/usr/bin/env python3
"""Render the eval fixtures into a bilingual, page-addressable demo PDF.

The UI highlights citation bounding boxes on a backend-rendered page image, so
the demo PDF intentionally keeps one policy article per page. Arabic is set in
a real Unicode font so extracted text and bounding boxes stay meaningful.

Usage:
    .venv/bin/python scripts/make_sample_pdf.py
    .venv/bin/python scripts/make_sample_pdf.py --output data/demo.pdf
"""

from __future__ import annotations

import argparse
import html
import re
import sys
from pathlib import Path

import pymupdf

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FIXTURES = PROJECT_ROOT / "eval" / "fixtures"
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "sample_bilingual_policy.pdf"

_ARABIC_FONT_CANDIDATES = (
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/Library/Fonts/Arial Unicode.ttf",
    "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSerif.ttf",
    "C:/Windows/Fonts/arialuni.ttf",
    "C:/Windows/Fonts/arial.ttf",
)

_ARTICLE_RE = re.compile(
    r"(?m)^(?=(?:Article|SECTION|Section|المادة|البند|الفصل)\s*[\d٠-٩]+.*$)"
)


def find_arabic_font() -> tuple[Path, str] | None:
    for candidate in _ARABIC_FONT_CANDIDATES:
        path = Path(candidate)
        if path.exists():
            return path.parent, path.name
    return None


def split_articles(text: str) -> list[tuple[str, str]]:
    """Return ``(heading, body)`` blocks, one per article."""
    blocks = [block.strip() for block in _ARTICLE_RE.split(text) if block.strip()]
    articles: list[tuple[str, str]] = []
    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if not lines:
            continue
        heading, body = lines[0], " ".join(lines[1:])
        articles.append((heading, body))
    return articles


def paragraph_html(text: str) -> str:
    escaped = html.escape(text)
    return f'<p dir="auto" style="text-align:start; margin:0 0 10px 0;">{escaped}</p>'


def article_html(heading: str, body: str, source: str) -> str:
    escaped_heading = html.escape(heading)
    return (
        '<div style="font-size:11.5pt; line-height:1.65;">'
        f'<div style="font-size:10pt; color:#64748b; margin-bottom:6px;">{html.escape(source)}</div>'
        f'<h1 style="font-size:17pt; margin:0 0 14px 0;">{escaped_heading}</h1>'
        f"{paragraph_html(body)}"
        '<div style="margin-top:26px; padding-top:8px; border-top:1px solid #cbd5e1; '
        'font-size:9pt; color:#64748b;">Sanad bilingual compliance demo · '
        "citation preview sample</div>"
        "</div>"
    )


def render(fixtures: Path, output: Path) -> list[Path]:
    sources = [
        fixtures / "sample_en_policy.txt",
        fixtures / "sample_ar_policy.txt",
        fixtures / "sample_mixed_policy.txt",
    ]
    font = find_arabic_font()
    if not font:
        raise SystemExit(
            "No Unicode Arabic font found. Install fonts-noto-core / Arial Unicode, "
            "or set the font in _ARABIC_FONT_CANDIDATES."
        )
    font_dir, font_name = font
    archive = pymupdf.Archive(str(font_dir))
    css = (
        f'@font-face {{font-family: sanad; src: url("{font_name}");}} '
        "body, p, h1 {font-family: sanad;}"
    )

    document = pymupdf.open()
    # Cover page -------------------------------------------------------------
    cover = document.new_page(width=595, height=842)
    cover_rect = pymupdf.Rect(56, 108, 539, 730)
    cover_html = (
        '<div style="font-size:12pt; line-height:1.7;">'
        '<div style="font-size:10pt; letter-spacing:2px; color:#0f766e;">SANAD · سند</div>'
        '<h1 style="font-size:30pt; margin:18px 0 12px 0;">Bilingual Compliance<br/>Demo Policy</h1>'
        '<p dir="rtl" style="text-align:right; font-size:17pt; margin:0 0 24px 0;">'
        "سياسة الامتثال ثنائية اللغة</p>"
        '<p style="color:#475569; font-size:12pt;">English, Arabic, and mixed-language '
        "policy excerpts with page-level citation anchors. Every article starts on a new "
        "page so the review UI can highlight the exact supporting passage.</p>"
        '<p dir="rtl" style="text-align:right; color:#475569; font-size:12pt;">'
        "مقتطفات سياسة باللغة الإنجليزية والعربية ومختلطة، مع مراسي استشهاد على مستوى الصفحة."
        "</p>"
        "</div>"
    )
    cover.insert_htmlbox(cover_rect, cover_html, css=css, archive=archive)

    rendered: list[Path] = []
    for source in sources:
        if not source.exists():
            raise SystemExit(f"Missing fixture: {source}")
        articles = split_articles(source.read_text(encoding="utf-8"))
        if not articles:
            raise SystemExit(f"No articles found in {source}")
        for heading, body in articles:
            page = document.new_page(width=595, height=842)
            page.insert_htmlbox(
                pymupdf.Rect(48, 52, 547, 790),
                article_html(heading, body, source.name),
                css=css,
                archive=archive,
            )
            rendered.append(source)

    output.parent.mkdir(parents=True, exist_ok=True)
    # HTML boxes embed the full Unicode font on every page. Subsetting before
    # saving turns a ~200 MB file into a ~100 KB one without losing glyphs.
    document.subset_fonts()
    document.save(str(output), garbage=4, deflate=True, clean=True)
    document.close()
    return rendered


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, default=DEFAULT_FIXTURES)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    try:
        articles = render(args.fixtures, args.output)
    except SystemExit as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"Wrote {args.output} ({len(articles) + 1} pages, {len(articles)} articles)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
