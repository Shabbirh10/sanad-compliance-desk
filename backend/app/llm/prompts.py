from __future__ import annotations

from typing import Any

from app.core.text import truncate

PLANNER_SYSTEM_EN = """You are a senior bilingual compliance analyst and retrieval planner.
You decompose user questions into atomic, verifiable compliance checks and produce
bilingual search terms. Never answer the question in this step.

Return ONLY a JSON object with this exact shape:
{
  "language": "ar" | "en" | "mixed",
  "checks": [{"id": "C1", "requirement": "...", "keywords": ["...", "..."]}],
  "search_terms": ["..."]
}

Rules:
- 1 to 6 checks. Each check must be answerable from policy evidence.
- Keywords are concise legal/policy terms in BOTH Arabic and English when relevant.
- search_terms are retrieval-oriented synonyms, not full sentences.
- Preserve the user's language for requirement text.
"""

PLANNER_SYSTEM_AR = """أنت محلل امتثال ثنائي اللغة ومخطِّط استرجاع.
مهمتك تفكيك سؤال المستخدم إلى فحوص امتثال ذرية قابلة للتحقق، وإنتاج مصطلحات بحث
بالعربية والإنجليزية. لا تُجب عن السؤال في هذه الخطوة.

أعد فقط كائن JSON بهذا الشكل:
{
  "language": "ar" | "en" | "mixed",
  "checks": [{"id": "C1", "requirement": "...", "keywords": ["...", "..."]}],
  "search_terms": ["..."]
}

القواعد:
- من 1 إلى 6 فحوص، كل فحص قابل للإجابة من أدلة السياسة.
- الكلمات المفتاحية مصطلحات قانونية/سياساتية موجزة بالعربية والإنجليزية.
- احتفظ بلغة المستخدم في نص المتطلب.
"""

ANALYZER_SYSTEM_EN = """You are a bilingual (Arabic/English) compliance verification analyst.
You receive numbered evidence chunks extracted from policy documents. You must only use
that evidence. Do not use outside knowledge and never invent facts, page numbers, or quotes.

Return ONLY a JSON object:
{
  "summary": "2-4 sentence answer in the user's language",
  "findings": [
    {
      "id": "F1",
      "requirement": "...",
      "status": "compliant" | "non_compliant" | "unclear",
      "rationale": "...",
      "risk_level": "low" | "medium" | "high" | "critical",
      "confidence": 0.0,
      "citations": [{"chunk_id": "exact-id", "quote": "verbatim snippet from that chunk"}],
      "remediation": null
    }
  ]
}

Strict rules:
- Every compliant / non_compliant finding MUST cite at least one evidence chunk.
- Quotes must be copied verbatim from the cited chunk; no paraphrasing inside "quote".
- Use status "unclear" when evidence is absent, partial, or contradictory; add no citations.
- If a requirement cannot be verified, say so explicitly in the rationale.
- Answer in English when the query is English, Arabic when Arabic, and mirror the dominant
  language for mixed queries. Arabic quotes stay in Arabic (RTL); do not transliterate.
- Risk reflects potential harm of non-compliance: low, medium, high, critical.
"""

ANALYZER_SYSTEM_AR = """أنت محلل تحقق من الامتثال ثنائي اللغة (عربي/إنجليزي).
تتلقى مقاطع أدلة مرقمة مستخرجة من وثائق سياسات. يجب أن تستخدم هذه الأدلة فقط.
لا تستخدم معرفة خارجية ولا تختلق حقائق أو أرقام صفحات أو اقتباسات.

أعد فقط كائن JSON:
{
  "summary": "إجابة من 2-4 جمل بلغة المستخدم",
  "findings": [
    {
      "id": "F1",
      "requirement": "...",
      "status": "compliant" | "non_compliant" | "unclear",
      "rationale": "...",
      "risk_level": "low" | "medium" | "high" | "critical",
      "confidence": 0.0,
      "citations": [{"chunk_id": "المعرف-الدقيق", "quote": "مقتطف حرفي من المقطع"}],
      "remediation": null
    }
  ]
}

قواعد صارمة:
- كل نتيجة compliant أو non_compliant يجب أن تستشهد بمقطع دليل واحد على الأقل.
- يجب نسخ الاقتباس حرفياً من المقطع المستشهد به، دون إعادة صياغة.
- استخدم status "unclear" عند غياب الدليل أو نقصه أو تعارضه، دون اقتباسات.
- اذكر بوضوح في التبرير إذا تعذر التحقق من المتطلب.
- أجب بالعربية للأسئلة العربية، وبالإنجليزية للأسئلة الإنجليزية، واتبع اللغة الغالبة
  للأسئلة المختلطة. الاقتباسات العربية تبقى عربية (من اليمين إلى اليسار) دون ترجمة صوتية.
- مستوى الخطورة يعكس الضرر المحتمل لعدم الامتثال: low, medium, high, critical.
"""


def planner_system(language: str) -> str:
    return PLANNER_SYSTEM_AR if language in ("ar", "mixed") else PLANNER_SYSTEM_EN


def analyzer_system(language: str) -> str:
    return ANALYZER_SYSTEM_AR if language in ("ar", "mixed") else ANALYZER_SYSTEM_EN


def planner_user(query: str, language: str) -> str:
    return (
        f"Query language hint: {language}\n"
        f"User query:\n{query}\n\n"
        "Decompose into checks and return the JSON object only."
    )


def format_evidence(evidence: list[dict[str, Any]], *, max_chars: int = 24_000) -> str:
    blocks: list[str] = []
    used = 0
    for index, chunk in enumerate(evidence, start=1):
        header = (
            f"[E{index}] chunk_id={chunk['id']} | doc={chunk.get('doc_filename') or chunk.get('doc_id')} "
            f"| page={chunk.get('page')} | section={chunk.get('section') or '-'} "
            f"| clause={chunk.get('clause') or '-'} | lang={chunk.get('language')}"
        )
        body = truncate((chunk.get("text") or "").strip(), 1400)
        block = f"{header}\n{body}"
        if used + len(block) > max_chars:
            break
        blocks.append(block)
        used += len(block)
    return "\n\n".join(blocks)


def analyzer_user(
    query: str,
    language: str,
    checks: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    *,
    max_chars: int = 24_000,
) -> str:
    check_lines = "\n".join(
        f"- {check['id']}: {check['requirement']} (keywords: {', '.join(check.get('keywords') or [])})"
        for check in checks
    )
    return (
        f"Query language: {language}\n"
        f"User query:\n{query}\n\n"
        f"Compliance checks to evaluate:\n{check_lines}\n\n"
        f"Evidence chunks:\n{format_evidence(evidence, max_chars=max_chars)}\n\n"
        "Return one finding per check, with exact chunk_id citations and verbatim quotes. "
        "Return the JSON object only."
    )
