from __future__ import annotations

from app.core.language import detect_language, direction_for_language, normalize_arabic, script_counts
from app.core.lexicon import canonical_concept, concept_coverage, concept_groups
from app.core.text import keyword_tokens, split_requirements, tokenize


def test_detect_language_english():
    assert detect_language("The policy requires encryption at rest.") == "en"


def test_detect_language_arabic():
    assert detect_language("يجب تشفير البيانات الشخصية أثناء التخزين.") == "ar"


def test_detect_language_mixed():
    text = "وفقاً لسياسة البيانات Data Policy يجب حماية personal data."
    assert detect_language(text) == "mixed"


def test_direction_and_script_counts():
    arabic, latin = script_counts("بيانات data")
    assert arabic > 0 and latin > 0
    assert direction_for_language("ar") == "rtl"
    assert direction_for_language("mixed") == "rtl"
    assert direction_for_language("en") == "ltr"


def test_normalize_arabic_removes_diacritics_and_folds_letters():
    raw = "الْإِحْتِفَاظُ بِالْبَيَانَاتِ"
    normalized = normalize_arabic(raw)
    assert "َ" not in normalized
    assert "إ" not in normalized
    assert "الاحتفاظ" in normalized


def test_normalize_arabic_folds_digits():
    assert normalize_arabic("المادة ١٢") == "الماده 12"
    assert normalize_arabic("۲۴") == "24"


def test_tokenize_arabic_without_stopwords():
    tokens = tokenize("يجب تشفير البيانات الشخصية في النظام")
    assert "تشفير" in tokens
    assert "البيانات" in tokens
    assert "في" not in tokens


def test_split_requirements_handles_bilingual_connectors():
    parts = split_requirements("Must encrypt data. Must retain logs for 24 months?")
    assert len(parts) == 2
    arabic = split_requirements("هل يجب التشفير؟ وهل يجب الإبلاغ عن الاختراق؟")
    assert len(arabic) >= 1


def test_arabic_prefix_concepts_bridge_languages():
    assert canonical_concept("بالبيانات") == "data"
    assert canonical_concept("الاحتفاظ") == "retention"
    assert canonical_concept("الإبلاغ") == "report"
    groups = concept_groups(keyword_tokens("كم مدة الاحتفاظ بالبيانات الشخصية؟"))
    coverage = concept_coverage(
        groups, "Personal data shall be deleted after 24 months. Retention applies."
    )
    assert coverage["coverage"] >= 0.5
    assert "retention" in coverage["matched"]


def test_concept_groups_merge_arabic_and_english_synonyms():
    groups = concept_groups(["اختراق", "breach", "incident", "البيانات", "data"])
    assert set(groups) == {"breach", "data"}
    assert len(groups["breach"]) == 3
