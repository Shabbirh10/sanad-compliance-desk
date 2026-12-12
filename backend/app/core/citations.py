from __future__ import annotations

import re
from collections import Counter
from typing import Any

from app.core.language import normalize_arabic
from app.core.text import keyword_tokens, split_sentences, tokenize, truncate

_PUNCT_RE = re.compile(r"[^\w\u0621-\u064a\u0660-\u0669\s]+", flags=re.UNICODE)


def normalize_for_match(text: str) -> str:
    normalized = normalize_arabic(text)
    normalized = _PUNCT_RE.sub(" ", normalized)
    return re.sub(r"\s+", " ", normalized).strip()


def quote_support_ratio(quote: str, source: str) -> float:
    """Return [0,1] support of a quote within a source chunk.

    Exact normalized containment is 1.0. Otherwise uses multiset token
    coverage, which tolerates whitespace, diacritics, and OCR noise.
    """
    if not quote or not source:
        return 0.0
    nq = normalize_for_match(quote)
    ns = normalize_for_match(source)
    if not nq or not ns:
        return 0.0
    if nq in ns:
        return 1.0
    quote_tokens = tokenize(quote, remove_stopwords=False)
    if not quote_tokens:
        return 0.0
    source_counter = Counter(tokenize(source, remove_stopwords=False))
    quote_counter = Counter(quote_tokens)
    covered = sum(min(count, source_counter[token]) for token, count in quote_counter.items())
    return round(covered / max(len(quote_tokens), 1), 4)


def best_quote(text: str, terms: list[str] | None = None, *, max_chars: int = 320) -> str:
    sentences = split_sentences(text) or [text]
    term_set = set(keyword_tokens(" ".join(terms or []), limit=24))
    best = sentences[0]
    best_score = -1.0
    for sentence in sentences:
        tokens = set(tokenize(sentence))
        score = len(tokens & term_set) / max(len(term_set), 1) if term_set else 0.0
        if score > best_score:
            best_score = score
            best = sentence
    return truncate(best.strip(), max_chars)


def merge_bboxes(boxes: list[list[float]] | list[tuple[float, ...]] | None) -> list[float] | None:
    if not boxes:
        return None
    x0 = min(float(box[0]) for box in boxes)
    y0 = min(float(box[1]) for box in boxes)
    x1 = max(float(box[2]) for box in boxes)
    y1 = max(float(box[3]) for box in boxes)
    return [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)]


def bbox_for_quote(chunk: dict[str, Any], quote: str) -> list[float] | None:
    anchors = chunk.get("anchors") or []
    normalized_quote = normalize_for_match(quote)
    best_box: list[float] | None = None
    best_score = 0.0
    for anchor in anchors:
        anchor_quote = anchor.get("quote") or ""
        score = quote_support_ratio(quote, anchor_quote)
        if score > best_score:
            best_score = score
            best_box = anchor.get("bbox")
    if best_box and best_score >= 0.35:
        return [float(value) for value in best_box]
    bbox = chunk.get("bbox")
    return [float(value) for value in bbox] if bbox else None


def citation_payload(chunk: dict[str, Any], quote: str | None = None) -> dict[str, Any]:
    chosen_quote = quote or best_quote(chunk.get("text", ""))
    return {
        "chunk_id": chunk["id"],
        "doc_id": chunk["doc_id"],
        "doc_filename": chunk.get("doc_filename") or chunk.get("filename"),
        "page": int(chunk.get("page") or 1),
        "section": chunk.get("section"),
        "clause": chunk.get("clause"),
        "quote": chosen_quote,
        "bbox": bbox_for_quote(chunk, chosen_quote),
        "language": chunk.get("language"),
        "is_table": bool(chunk.get("is_table")),
    }


def dedupe_citations(citations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str]] = set()
    result: list[dict[str, Any]] = []
    for citation in citations:
        key = (str(citation.get("chunk_id")), normalize_for_match(str(citation.get("quote", "")))[:120])
        if key in seen:
            continue
        seen.add(key)
        result.append(citation)
    return result
