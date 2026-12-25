#!/usr/bin/env python3
"""Seed the fictional Nour Financial Group corpus and run demo queries.

Direct mode (default) initialises the application runtime in-process, ingests
the documents in ``samples/corpus``, and prints the resulting document IDs plus
a set of example compliance reviews. It needs no running server.

API mode (``--api``) performs the same steps against a running backend using
the public HTTP API, which is useful for Docker Compose verification. ``--reset``
removes previously ingested documents first and is available in direct mode.

The demo queries are intentionally scoped to the corpus documents and include
the phrase a reviewer should see in the cited evidence. A quick ``checks=ok``
line confirms the seeded retrieval is healthy before a demo.

Usage:
    .venv/bin/python scripts/seed_demo.py
    .venv/bin/python scripts/seed_demo.py --reset
    .venv/bin/python scripts/seed_demo.py --api --base-url http://localhost:8000
    .venv/bin/python scripts/seed_demo.py --corpus samples/corpus
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

DEFAULT_CORPUS = PROJECT_ROOT / "samples" / "corpus"
DEFAULT_API = "http://localhost:8000"

CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".txt": "text/plain",
}

EN_POLICY = "nour_data_protection_policy_en.pdf"
AR_POLICY = "nour_siyasat_himayat_aldata_ar.pdf"
INCIDENT = "nour_incident_response_plan_mixed.pdf"
RETENTION = "nour_records_retention_schedule.md"
VENDOR = "nour_vendor_risk_assessment.docx"
AR_NOTICE = "nour_employee_privacy_notice_ar.txt"


@dataclass(frozen=True)
class DemoQuery:
    label: str
    query: str
    documents: tuple[str, ...] = ()
    expected_any: tuple[str, ...] = ()
    expected_status: str | None = None
    note: str = ""


DEMO_QUERIES: tuple[DemoQuery, ...] = (
    DemoQuery(
        label="breach-window",
        query="Within what time must NFG notify the competent supervisory authority of a notifiable personal data breach?",
        documents=(EN_POLICY, INCIDENT),
        expected_any=("72 hours", "72-hour"),
        note="Regulator notification within 72 hours.",
    ),
    DemoQuery(
        label="cctv-retention",
        query="How long may CCTV footage be retained?",
        documents=(EN_POLICY, RETENTION),
        expected_any=("30 days", "cctv"),
        note="CCTV footage is kept for 30 days.",
    ),
    DemoQuery(
        label="encryption",
        query="What encryption standard applies to personal data at rest?",
        documents=(EN_POLICY, VENDOR),
        expected_any=("aes-256", "encryption at rest"),
        note="AES-256 for data at rest.",
    ),
    DemoQuery(
        label="vendor-audit",
        query="Must high-risk vendors be audited every year?",
        documents=(EN_POLICY, VENDOR),
        expected_any=("annually", "annual audit", "every year"),
        note="High-risk vendors are audited annually.",
    ),
    DemoQuery(
        label="cross-border",
        query="What approvals and assessments are required before transferring personal data outside the Kingdom?",
        documents=(EN_POLICY, INCIDENT),
        expected_any=("transfer impact assessment", "written approval", "cpo"),
        note="Transfer impact assessment plus prior CPO written approval.",
    ),
    DemoQuery(
        label="retention-ar",
        query="كم مدة الاحتفاظ بسجلات الموظفين بعد انتهاء الخدمة؟",
        documents=(AR_NOTICE, AR_POLICY),
        expected_any=("سبع سنوات", "٧ سنوات", "7 سنوات"),
        note="Employee records are retained for seven years.",
    ),
    DemoQuery(
        label="transfer-ar",
        query="ما هي الموافقة المطلوبة قبل نقل البيانات الشخصية خارج المملكة؟",
        documents=(AR_POLICY,),
        expected_any=("موافقة خطية", "مسؤول حماية البيانات"),
        note="Prior written approval from the data protection officer.",
    ),
    DemoQuery(
        label="rights-mixed",
        query="خلال كم يوماً يجب الرد على طلب صاحب البيانات؟ How long does the team have to answer a data subject request?",
        documents=(AR_NOTICE, EN_POLICY),
        expected_any=("٣٠", "30 يوماً", "30 calendar days", "30 days"),
        note="Verified requests are answered within 30 calendar days.",
    ),
    DemoQuery(
        label="refusal",
        query="What is the exact administrative penalty for a data breach?",
        expected_status="insufficient_evidence",
        note="No penalty amount is stated; the answer declines to invent one.",
    ),
)


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def content_type_for(path: Path) -> str:
    suffix = path.suffix.lower()
    try:
        return CONTENT_TYPES[suffix]
    except KeyError as exc:
        raise SystemExit(
            f"Unsupported corpus file {path.name!r}. Supported: {', '.join(sorted(CONTENT_TYPES))}"
        ) from exc


def corpus_files(corpus: Path) -> list[Path]:
    if not corpus.is_dir():
        raise SystemExit(f"Missing corpus directory: {corpus}")
    files = sorted(
        path
        for path in corpus.iterdir()
        if path.is_file() and path.suffix.lower() in CONTENT_TYPES
    )
    if not files:
        raise SystemExit(f"No supported documents found in {corpus}")
    return files


def check_expectations(payload: dict[str, Any], demo: DemoQuery) -> list[str]:
    """Return human-readable check results for one review."""
    checks: list[str] = []
    status = payload.get("status") or ""
    if demo.expected_status and status != demo.expected_status:
        checks.append(f"status {status!r} != {demo.expected_status!r}")
    if demo.expected_any:
        from app.core.language import normalize_arabic

        haystack = " ".join(
            [
                payload.get("summary") or "",
                *[citation.get("quote") or "" for citation in payload.get("citations") or []],
            ]
        )
        normalized = normalize_arabic(haystack)
        if not any(normalize_arabic(needle) in normalized for needle in demo.expected_any):
            checks.append("expected phrase not found in summary or citations")
    return checks


def _print_result(demo: DemoQuery, payload: dict[str, Any]) -> bool:
    citations = payload.get("citations") or []
    findings = payload.get("findings") or []
    problems = check_expectations(payload, demo)
    verdict = "ok" if not problems else "CHECK"
    print(
        f"  [{demo.label:<15}] status={payload.get('status'):<22} "
        f"lang={payload.get('language'):<5} citations={len(citations):<2} "
        f"findings={len(findings):<2} checks={verdict}"
    )
    if demo.note:
        print(f"      expected: {demo.note}")
    summary = (payload.get("summary") or "").replace("\n", " ").strip()
    if summary:
        print(f"      summary:  {summary[:170]}")
    for citation in citations[:2]:
        quote = (citation.get("quote") or "").replace("\n", " ").strip()
        page = citation.get("page")
        filename = citation.get("doc_filename") or "document"
        print(f"      evidence: {filename} p.{page} · {quote[:140]}")
    for problem in problems:
        print(f"      problem:  {problem}")
    return not problems


def reset_direct(runtime: Any) -> int:
    documents, total = runtime.store.list_documents(limit=1000, offset=0)
    removed = 0
    for document in documents:
        storage_path = document.get("storage_path")
        if runtime.store.delete_document(document["id"]):
            removed += 1
        if storage_path:
            Path(storage_path).unlink(missing_ok=True)
    print(f"Reset: removed {removed}/{total} document(s) and their uploaded files.")
    return removed


# --------------------------------------------------------------------------- #
# Direct (in-process) mode
# --------------------------------------------------------------------------- #
def run_direct(corpus: Path, reset: bool, skip_queries: bool = False) -> int:
    from app.config import get_settings
    from app.runtime import Runtime

    settings = get_settings()
    runtime = Runtime(settings)
    if not runtime.ensure_initialized():
        print(f"Runtime failed: {runtime.init_error}", file=sys.stderr)
        return 1
    doc_ids: dict[str, str] = {}
    all_ok = True
    try:
        print(
            f"Runtime: db={runtime.store.backend} embedder={runtime.embedder.name} "
            f"reranker={runtime.reranker.name} llm={runtime.llm.name}"
        )
        if reset:
            reset_direct(runtime)

        for source in corpus_files(corpus):
            result = runtime.ingestion.ingest_upload(
                source.name, source.read_bytes(), content_type_for(source)
            )
            document = result["document"]
            doc_ids[source.name] = document["id"]
            suffix = " (deduplicated)" if result.get("deduplicated") else ""
            print(
                f"Ingested {source.name:<42} id={document['id']} "
                f"lang={document['language']:<5} pages={document['page_count']:<3} "
                f"chunks={document['chunk_count']:<3}{suffix}"
            )

        if skip_queries:
            print("\nSeed complete (skipped demo queries).")
            return 0

        print("\nDemo queries:")
        for demo in DEMO_QUERIES:
            scope = [doc_ids[name] for name in demo.documents if name in doc_ids] or None
            response = runtime.compliance.evaluate(demo.query, doc_ids=scope)
            all_ok = _print_result(demo, response.model_dump()) and all_ok
    finally:
        runtime.close()
    if not all_ok:
        print("\nOne or more demo checks failed. Inspect the output above.", file=sys.stderr)
        return 1
    print("\nSeed complete. Open the frontend at http://localhost:3000 to explore the corpus.")
    return 0


# --------------------------------------------------------------------------- #
# API mode
# --------------------------------------------------------------------------- #
def run_api(
    base_url: str, corpus: Path, api_key: str | None, reset: bool, skip_queries: bool = False
) -> int:
    import httpx

    if reset:
        print(
            "Note: --reset is only supported in direct mode. "
            "Remove data/ or the database volume to reset an API deployment.",
            file=sys.stderr,
        )
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    timeout = httpx.Timeout(180.0)
    with httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout, headers=headers) as client:
        health = client.get("/health")
        if health.status_code != 200:
            print(f"Health check failed: {health.status_code} {health.text}", file=sys.stderr)
            return 1
        print(f"Backend: {health.json().get('status')} ({base_url})")

        doc_ids: dict[str, str] = {}
        for source in corpus_files(corpus):
            with source.open("rb") as handle:
                response = client.post(
                    "/api/v1/documents/ingest",
                    files={"file": (source.name, handle, content_type_for(source))},
                )
            if response.status_code not in (200, 201):
                print(
                    f"Ingest failed for {source.name}: {response.status_code} {response.text}",
                    file=sys.stderr,
                )
                return 1
            payload = response.json()
            document = payload["document"]
            doc_ids[source.name] = document["id"]
            suffix = " (deduplicated)" if payload.get("deduplicated") else ""
            print(
                f"Ingested {source.name:<42} id={document['id']} "
                f"lang={document['language']:<5} pages={document['page_count']:<3} "
                f"chunks={document['chunk_count']:<3}{suffix}"
            )

        if skip_queries:
            print("\nSeed complete (skipped demo queries).")
            return 0

        print("\nDemo queries:")
        all_ok = True
        for demo in DEMO_QUERIES:
            scope = [doc_ids[name] for name in demo.documents if name in doc_ids] or None
            body: dict[str, Any] = {"query": demo.query, "doc_ids": scope}
            response = client.post("/api/v1/compliance/evaluate", json=body)
            if response.status_code != 200:
                print(f"Evaluate failed: {response.status_code} {response.text}", file=sys.stderr)
                return 1
            all_ok = _print_result(demo, response.json()) and all_ok
    if not all_ok:
        print("\nOne or more demo checks failed. Inspect the output above.", file=sys.stderr)
        return 1
    print("\nSeed complete. Open the frontend and select the ingested documents.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--corpus",
        type=Path,
        default=DEFAULT_CORPUS,
        help="Directory of PDF, DOCX, Markdown, and text files to ingest.",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Delete previously ingested documents before seeding (direct mode).",
    )
    parser.add_argument(
        "--skip-queries",
        action="store_true",
        help="Only ingest the corpus and skip running demo evaluation queries.",
    )
    parser.add_argument(
        "--api", action="store_true", help="Use the HTTP API instead of the in-process runtime."
    )
    parser.add_argument("--base-url", default=DEFAULT_API)
    parser.add_argument("--api-key", default=None, help="Optional bearer token for an API gateway.")
    args = parser.parse_args(argv)
    corpus = args.corpus.resolve()
    corpus_files(corpus)  # fail fast with a clear message
    if args.api:
        return run_api(args.base_url, corpus, args.api_key, args.reset, args.skip_queries)
    return run_direct(corpus, args.reset, args.skip_queries)


if __name__ == "__main__":
    raise SystemExit(main())
