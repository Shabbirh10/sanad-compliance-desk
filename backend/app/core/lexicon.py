from __future__ import annotations

import re

from app.core.citations import normalize_for_match
from app.core.language import contains_arabic, normalize_arabic
from app.core.text import keyword_tokens

# Concept groups bridge Arabic and English policy terminology. Keys are the
# canonical concept; values are surface forms in both languages.
TERM_MAP: dict[str, list[str]] = {
    "data": ["بيانات", "data"],
    "personal": ["شخصية", "personal"],
    "protection": ["حماية", "protection"],
    "privacy": ["خصوصية", "privacy"],
    "consent": ["موافقة", "consent", "approval"],
    "retention": ["احتفاظ", "retention", "retain"],
    "breach": ["اختراق", "breach", "incident"],
    "security": ["أمن", "security", "secure"],
    "encryption": ["تشفير", "encryption", "encrypted"],
    "transfer": ["نقل", "transfer", "cross-border"],
    "third": ["طرف", "third-party", "third", "party"],
    "access": ["وصول", "access"],
    "audit": ["تدقيق", "audit", "review"],
    "disclosure": ["إفصاح", "disclosure", "disclose"],
    "penalty": ["غرامة", "penalty", "fine", "sanction"],
    "policy": ["سياسة", "policy"],
    "compliance": ["امتثال", "compliance"],
    "employee": ["موظف", "employee", "staff"],
    "training": ["تدريب", "training"],
    "records": ["سجلات", "records"],
    "destruction": ["إتلاف", "destruction", "disposal", "deletion", "deleted"],
    "processor": ["معالج", "processor"],
    "controller": ["مراقب", "controller"],
    "authority": ["سلطة", "authority", "regulator"],
    "report": ["إبلاغ", "إشعار", "report", "notify", "notified", "notice", "notification"],
    "risk": ["مخاطر", "risk"],
    "assessment": ["تقييم", "assessment"],
    "business": ["أعمال", "business"],
    "continuity": ["استمرارية", "continuity"],
    "vendor": ["مورد", "vendor", "supplier"],
    "contract": ["عقد", "contract"],
    "confidential": ["سري", "confidential"],
    "password": ["كلمة المرور", "password"],
    "authentication": ["مصادقة", "authentication"],
    "prohibited": ["محظور", "يحظر", "حظر", "ممنوع", "prohibit", "prohibited", "forbidden", "ban"],
    "required": ["يلتزم", "تلتزم", "إلزامي", "مطلوب", "required", "require", "mandatory", "must"],
}

OBLIGATION_CUES = (
    " must ", " shall ", " required ", " requires ", " obligated ", " is required ",
    " will ", " are required ", "يجب", "يلتزم", "تلتزم", "يتعين", "إلزامي", "الزامي", "يُطلب",
)
PROHIBITION_CUES = (
    "must not", "shall not", "may not", "prohibited", "not permitted", "not allowed",
    "cannot", "not disclose", "no disclosure", "لا يجوز", "لا يسمح", "محظور", "يحظر",
    "يمنع", "غير مسموح", "لا يتم",
)

# Domain concepts whose absence makes a "strong" lexical match misleading.
CRITICAL_CONCEPTS = {
    "penalty", "retention", "consent", "breach", "encryption", "transfer",
    "disclosure", "audit", "training", "destruction", "processor", "controller",
    "vendor", "contract", "password", "authentication", "report", "assessment",
    "access", "prohibited", "risk", "security", "privacy",
}

_ARABIC_PREFIXES = ("وال", "بال", "كال", "فال", "ال", "لل", "بل")


def arabic_variants(token: str) -> set[str]:
    variants = {token}
    for prefix in _ARABIC_PREFIXES:
        if token.startswith(prefix) and len(token) > len(prefix) + 1:
            variants.add(token[len(prefix):])
    if token and token[0] in "وبلكف" and len(token) > 3:
        variants.add(token[1:])
    return variants


def canonical_concept(term: str) -> str | None:
    token = normalize_arabic(term)
    if not token:
        return None
    variants = arabic_variants(token)
    for key, values in TERM_MAP.items():
        normalized_values = {normalize_arabic(value) for value in values}
        if key in variants or variants & normalized_values:
            return key
        if len(token) >= 4 and any(
            len(value) >= 4 and (value in token or token in value) for value in normalized_values
        ):
            return key
    return None


def concept_groups(terms: list[str]) -> dict[str, set[str]]:
    groups: dict[str, set[str]] = {}
    for term in terms:
        cleaned = term.strip()
        if not cleaned:
            continue
        canonical = canonical_concept(cleaned) or normalize_arabic(cleaned)
        if not canonical:
            continue
        # Include the canonical English key so cross-language evidence matches.
        groups.setdefault(canonical, set()).update({cleaned, canonical})
    return groups


def _term_present(term: str, text: str, tokens: set[str], text_normalized: str) -> bool:
    normalized = normalize_for_match(term)
    if not normalized:
        return False
    if " " in normalized:
        return normalized in text_normalized
    if normalized in tokens:
        return True
    if contains_arabic(normalized) and len(normalized) >= 3:
        return normalized in text_normalized
    if len(normalized) >= 4:
        prefix = normalized[:5]
        return any(
            len(token) >= 4 and (token.startswith(prefix) or normalized.startswith(token[:5]))
            for token in tokens
        )
    return False


def group_present(
    canonical: str,
    variants: set[str],
    text: str,
    *,
    tokens: set[str] | None = None,
    text_normalized: str | None = None,
) -> bool:
    tokens = tokens if tokens is not None else set(keyword_tokens(text, limit=500))
    text_normalized = text_normalized if text_normalized is not None else normalize_for_match(text)
    for variant in variants:
        if _term_present(variant, text, tokens, text_normalized):
            return True
    if canonical == "prohibited" and has_cue(text, PROHIBITION_CUES):
        return True
    if canonical == "required" and has_cue(text, OBLIGATION_CUES):
        return True
    return False


def concept_coverage(groups: dict[str, set[str]], text: str) -> dict[str, object]:
    tokens = set(keyword_tokens(text, limit=500))
    normalized = normalize_for_match(text)
    matched: list[str] = []
    missing: list[str] = []
    for canonical, variants in groups.items():
        if group_present(canonical, variants, text, tokens=tokens, text_normalized=normalized):
            matched.append(canonical)
        else:
            missing.append(canonical)
    coverage = len(matched) / len(groups) if groups else 0.0
    return {
        "coverage": coverage,
        "matched": matched,
        "missing": missing,
        "critical_missing": [concept for concept in missing if concept in CRITICAL_CONCEPTS],
    }


def has_cue(text: str, cues: tuple[str, ...]) -> bool:
    """Word-boundary cue detection (prevents 'must not' matching 'must notify')."""
    normalized = normalize_for_match(text)
    for cue in cues:
        needle = normalize_for_match(cue).strip()
        if not needle:
            continue
        suffix = r"(?![a-z0-9])"
        if needle in ("must", "shall", "will"):
            # "must not" is a prohibition, not an obligation.
            suffix = r"(?!\s+not\b)(?![a-z0-9])"
        if re.search(r"(?<![a-z0-9])" + re.escape(needle) + suffix, normalized):
            return True
    return False
