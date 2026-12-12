from __future__ import annotations

import re

from app.core.language import normalize_arabic, script_counts

TOKEN_RE = re.compile(r"[a-z0-9]+(?:[._-][a-z0-9]+)*|[\u0621-\u064a\u066e-\u06d3][\u0621-\u064a\u066e-\u06d3\u064b-\u065f]*")
SENTENCE_BOUNDARY_RE = re.compile(r"(?<=[.!?؟])\s+(?=[A-Za-z\u0600-\u06FF\"'«»])|\n+")

EN_STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with", "by", "is", "are",
    "was", "were", "be", "been", "being", "this", "that", "these", "those", "it", "its", "as",
    "at", "from", "we", "our", "you", "your", "they", "their", "he", "she", "his", "her", "i",
    "do", "does", "did", "have", "has", "had", "will", "would", "can", "could", "should", "may",
    "might", "must", "not", "no", "if", "then", "than", "which", "who", "whom", "whose", "what",
    "when", "where", "why", "how", "all", "any", "each", "such", "there", "here", "about", "into",
    "over", "under", "between", "also", "more", "most", "other", "some", "only", "own", "same",
}
AR_STOPWORDS = {
    "في", "من", "على", "الى", "إلى", "عن", "مع", "هذا", "هذه", "ذلك", "تلك", "التي", "الذي",
    "الذين", "كان", "كانت", "يكون", "تكون", "هل", "ما", "ماذا", "لماذا", "كيف", "أين", "متى",
    "و", "أو", "ثم", "لكن", "بل", "قد", "لقد", "كل", "بعض", "أي", "اي", "انه", "أنه", "انها",
    "أنها", "هو", "هي", "هم", "نحن", "انا", "أنا", "انت", "أنت", "يجب", "ينبغي", "يمكن",
    "لا", "غير", "بين", "عند", "حيث", "كما", "ايضا", "أيضاً", "كذلك", "وفق", "وفقا", "وفقاً",
}
STOPWORDS = EN_STOPWORDS | {normalize_arabic(word) for word in AR_STOPWORDS}


def tokenize(text: str, *, remove_stopwords: bool = True) -> list[str]:
    """Script-aware tokenizer. Arabic text is normalized before tokenization."""
    normalized = normalize_arabic(text)
    tokens = TOKEN_RE.findall(normalized)
    if remove_stopwords:
        tokens = [token for token in tokens if token not in STOPWORDS and len(token) > 1]
    return tokens


def keyword_tokens(text: str, *, limit: int = 24) -> list[str]:
    """Unique content tokens in first-seen order."""
    seen: set[str] = set()
    result: list[str] = []
    for token in tokenize(text):
        if token not in seen:
            seen.add(token)
            result.append(token)
        if len(result) >= limit:
            break
    return result


def split_sentences(text: str) -> list[str]:
    """Split on Latin and Arabic sentence terminators, preserving content."""
    text = re.sub(r"[ \t]+", " ", text.strip())
    if not text:
        return []
    parts = SENTENCE_BOUNDARY_RE.split(text)
    sentences = [part.strip() for part in parts if part and part.strip()]
    return sentences or [text]


def split_requirements(query: str) -> list[str]:
    """Split a multi-part compliance question into atomic requirements."""
    cleaned = query.strip()
    if not cleaned:
        return []
    # Keep quoted strings intact.
    placeholders: dict[str, str] = {}

    def _protect(match: re.Match[str]) -> str:
        key = f"__Q{len(placeholders)}__"
        placeholders[key] = match.group(0)
        return key

    protected = re.sub(r"[\"'“”«»](.+?)[\"'“”«»]", _protect, cleaned)
    parts = re.split(
        r"(?<=[.!?؟])\s+(?=[A-Za-z\u0600-\u06FF\"'«»])|\n+|\s+(?:and|also|plus)\s+|(?:^|\s)و(?=\s)",
        protected,
        flags=re.IGNORECASE,
    )
    requirements: list[str] = []
    for part in parts:
        part = part.strip(" .؟?،,")
        if not part:
            continue
        for key, value in placeholders.items():
            part = part.replace(key, value)
        if len(tokenize(part)) >= 2:
            requirements.append(part)
    if not requirements:
        requirements = [cleaned]
    return requirements[:6]


def truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: max(limit - 1, 0)].rstrip() + "…"


def clamp_language(text: str) -> str:
    """Return ar/en/mixed based on letter counts, used for UI direction."""
    arabic, latin = script_counts(text)
    if arabic and latin:
        return "mixed"
    return "ar" if arabic else "en"
