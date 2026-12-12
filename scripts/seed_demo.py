#!/usr/bin/env python3
"""Seed the demo knowledge base and run bilingual smoke queries.

Direct mode (default) initialises the application runtime in-process, ingests
the fixture policies, and prints the resulting document IDs plus a sample
compliance evaluation. It needs no running server.

API mode (``--api``) performs the same steps against a running backend using
the public HTTP API, which is useful for Docker Compose verification.

Usage:
    .venv/bin/python scripts/seed_demo.py
    .venv/bin/python scripts/seed_demo.py --api --base-url http://localhost:8000
    .venv/bin/python scripts/seed_demo.py --pdf data/sample_bilingual_policy.pdf
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

DEFAULT_FIXTURES = PROJECT_ROOT / "eval" / "fixtures"
DEFAULT_API = "http://localhost:8000"

DEMO_QUERIES = (
    (
        "en",
        "Does the policy require encryption of personal data at rest?",
        "sample_en_policy.txt",
    ),
    (
        "ar",
        "كم مدة الاحتفاظ بالبيانات الشخصية؟",
        "sample_ar_policy.txt",
    ),
    (
        "mixed",
        "ما هي المدة المحددة للإبلاغ عن personal data breach؟",
        "sample_mixed_policy.txt",
    ),
    (
        "refusal",
        "What is the exact administrative penalty for a data breach?",
        "sample_en_policy.txt",
    ),
)


def _print_result(label: str, payload: dict[str, Any]) -> None:
    print(
        f"  [{label:<7}] status={payload.get('status'):<22} "
        f"lang={payload.get('language'):<5} citations={len(payload.get('citations') or [])} "
        f"findings={len(payload.get('findings') or [])}"
    )
    summary = (payload.get("summary") or "").replace("\n", " ")
    if summary:
        print(f"            {summary[:150]}")


def run_direct(fixtures: Path, pdf: Path | None) -> int:
    from app.runtime import Runtime
    from app.config import get_settings

    settings = get_settings()
    runtime = Runtime(settings)
    if not runtime.ensure_initialized():
        print(f"Runtime failed: {runtime.init_error}", file=sys.stderr)
        return 1
    doc_ids: dict[str, str] = {}
    try:
        print(f"Runtime: db={runtime.store.backend} embedder={runtime.embedder.name} "
              f"reranker={runtime.reranker.name} llm={runtime.llm.name}")
        sources = sorted(fixtures.glob("*.txt"))
        if pdf and pdf.exists():
            sources.append(pdf)
        for source in sources:
            content_type = "application/pdf" if source.suffix.lower() == ".pdf" else "text/plain"
            result = runtime.ingestion.ingest_upload(
                source.name, source.read_bytes(), content_type
            )
            document = result["document"]
            doc_ids[source.name] = document["id"]
            suffix = " (deduplicated)" if result.get("deduplicated") else ""
            print(
                f"Ingested {source.name:<28} id={document['id']} "
                f"lang={document['language']:<5} chunks={document['chunk_count']}{suffix}"
            )
        print("\nSmoke queries:")
        for label, query, filename in DEMO_QUERIES:
            doc_id = doc_ids.get(filename)
            response = runtime.compliance.evaluate(query, doc_ids=[doc_id] if doc_id else None)
            _print_result(label, response.model_dump())
    finally:
        runtime.close()
    print("\nOpen the frontend at http://localhost:3000 and select the seeded documents.")
    return 0


def run_api(base_url: str, fixtures: Path, pdf: Path | None, api_key: str | None) -> int:
    import httpx

    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    timeout = httpx.Timeout(120.0)
    with httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout, headers=headers) as client:
        health = client.get("/api/v1/health")
        if health.status_code != 200:
            print(f"Health check failed: {health.status_code} {health.text}", file=sys.stderr)
            return 1
        print(f"Backend: {health.json().get('status')} ({base_url})")
        sources = sorted(fixtures.glob("*.txt"))
        if pdf and pdf.exists():
            sources.append(pdf)
        doc_ids: dict[str, str] = {}
        for source in sources:
            content_type = "application/pdf" if source.suffix.lower() == ".pdf" else "text/plain"
            with source.open("rb") as handle:
                response = client.post(
                    "/api/v1/documents/ingest",
                    files={"file": (source.name, handle, content_type)},
                )
            if response.status_code not in (200, 201):
                print(f"Ingest failed for {source.name}: {response.status_code} {response.text}",
                      file=sys.stderr)
                return 1
            payload = response.json()
            document = payload["document"]
            doc_ids[source.name] = document["id"]
            suffix = " (deduplicated)" if payload.get("deduplicated") else ""
            print(
                f"Ingested {source.name:<28} id={document['id']} "
                f"lang={document['language']:<5} chunks={document['chunk_count']}{suffix}"
            )
        print("\nSmoke queries:")
        for label, query, filename in DEMO_QUERIES:
            doc_id = doc_ids.get(filename)
            body: dict[str, Any] = {"query": query, "doc_ids": [doc_id] if doc_id else None}
            response = client.post("/api/v1/compliance/evaluate", json=body)
            if response.status_code != 200:
                print(f"Evaluate failed: {response.status_code} {response.text}", file=sys.stderr)
                return 1
            _print_result(label, response.json())
    print("\nSeed complete. Open the frontend and select the ingested documents.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, default=DEFAULT_FIXTURES)
    parser.add_argument("--pdf", type=Path, help="Optional PDF to ingest (for page preview).")
    parser.add_argument("--api", action="store_true", help="Use the HTTP API instead of in-process runtime.")
    parser.add_argument("--base-url", default=DEFAULT_API)
    parser.add_argument("--api-key", default=None, help="Optional bearer token for an API gateway.")
    args = parser.parse_args(argv)
    if not args.fixtures.exists():
        print(f"Missing fixtures directory: {args.fixtures}", file=sys.stderr)
        return 1
    if args.api:
        return run_api(args.base_url, args.fixtures, args.pdf, args.api_key)
    return run_direct(args.fixtures, args.pdf)


if __name__ == "__main__":
    raise SystemExit(main())
