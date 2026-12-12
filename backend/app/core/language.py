from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

ARABIC_LETTER_RE = re.compile(r"[\u0621-\u064a\u066e-\u06d3\u06fa-\u06fc]")
LATIN_LETTER_RE = re.compile(r"[A-Za-z]")
ARABIC_DIACRITICS_RE = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")
ARABIC_INDIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
EXTENDED_ARABIC_INDIC_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")
WHITESPACE_RE = re.compile(r"\s+")

_ALEF_VARIANTS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا"})
_YA_VARIANTS = str.maketrans({"ى": "ي", "ئ": "ي", "ؤ": "و", "ة": "ه"})


@dataclass(frozen=True)
class LanguageProfile:
    language: str
    arabic_chars: int
    latin_chars: int

    @property
    def direction(self) -> str:
        return "rtl" if self.language in ("ar", "mixed") else "ltr"


def script_counts(text: str) -> tuple[int, int]:
    # PDF text extraction often returns Arabic presentation forms (U+FE70..)
    # and decomposed letters; NFKC folds them back to base Arabic letters.
    normalized = unicodedata.normalize("NFKC", text or "")
    arabic = len(ARABIC_LETTER_RE.findall(normalized))
    latin = len(LATIN_LETTER_RE.findall(normalized))
    return arabic, latin


def detect_language(text: str, *, mixed_threshold: float = 0.18, min_minority: int = 4) -> str:
    """Detect ar / en / mixed using letter-script proportions.

    A document with a meaningful minority script is tagged ``mixed`` so that
    Arabic clauses are not silently treated as LTR English text.
    """
    if not text or not text.strip():
        return "en"
    arabic, latin = script_counts(text)
    total = arabic + latin
    if total == 0:
        return "en"
    if arabic == 0:
        return "en"
    if latin == 0:
        return "ar"
    minority = min(arabic, latin)
    majority = max(arabic, latin)
    if minority >= min_minority and (minority / total) >= mixed_threshold:
        return "mixed"
    return "ar" if arabic > latin else "en"


def language_profile(text: str) -> LanguageProfile:
    arabic, latin = script_counts(text)
    return LanguageProfile(detect_language(text), arabic, latin)


def direction_for_language(language: str) -> str:
    return "rtl" if language in ("ar", "mixed") else "ltr"


def contains_arabic(text: str) -> bool:
    return bool(ARABIC_LETTER_RE.search(text))


def normalize_arabic(text: str) -> str:
    """Normalize Arabic for lexical matching while preserving the display text.

    - NFKC + Arabic-Indic digit folding
    - remove tashkeel/tatweel
    - fold alef/ya/ta-marbuta variants
    - lowercase Latin text
    - collapse whitespace
    """
    if not text:
        return ""
    normalized = unicodedata.normalize("NFKC", text)
    normalized = normalized.translate(ARABIC_INDIC_DIGITS).translate(EXTENDED_ARABIC_INDIC_DIGITS)
    normalized = ARABIC_DIACRITICS_RE.sub("", normalized)
    normalized = normalized.translate(_ALEF_VARIANTS).translate(_YA_VARIANTS)
    normalized = normalized.casefold()
    normalized = normalized.replace("\u200f", "").replace("\u200e", "")
    normalized = WHITESPACE_RE.sub(" ", normalized)
    return normalized.strip()


def is_rtl(language: str) -> bool:
    return direction_for_language(language) == "rtl"
