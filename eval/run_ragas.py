#!/usr/bin/env python3
"""Bilingual compliance evaluation harness.

The harness ingests the fixture policies, runs every golden question through
the real LangGraph workflow, and reports retrieval / grounding quality.

Two evaluation back-ends are supported:

``offline`` (default)
    Deterministic proxy metrics computed locally. No API keys, no ``ragas``
    install, and no network access are required. This is the mode used in CI.

``ragas``
    The official RAGAS metrics. Requires the ``eval`` extra
    (``pip install '.[eval]'``) and a configured OpenAI-compatible endpoint
    because RAGAS itself makes LLM calls.

Examples
--------
    PYTHONPATH=backend .venv/bin/python eval/run_ragas.py
    PYTHONPATH=backend .venv/bin/python eval/run_ragas.py --mode ragas
    PYTHONPATH=backend .venv/bin/python eval/run_ragas.py --strict
"""

from __future__ import annotations

import argparse
import json
import logging
import shutil
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import Settings  # noqa: E402
from app.core.citations import normalize_for_match, quote_support_ratio  # noqa: E402
from app.core.lexicon import canonical_concept  # noqa: E402
from app.core.text import tokenize  # noqa: E402
from app.runtime import Runtime  # noqa: E402

LOGGER = logging.getLogger("sanad.eval")

DEFAULT_DATASET = PROJECT_ROOT / "eval" / "datasets" / "bilingual_compliance.jsonl"
DEFAULT_FIXTURES = PROJECT_ROOT / "eval" / "fixtures"
DEFAULT_OUTPUT = PROJECT_ROOT / "eval" / "results" / "latest.json"

# Metric names that are computed locally in every mode.
OFFLINE_METRICS = (
    "faithfulness",
    "answer_relevancy",
    "answer_correctness",
    "context_precision",
    "context_recall",
    "retrieval_hit",
    "citation_accuracy",
    "status_accuracy",
    "refusal_accuracy",
    "language_accuracy",
)

DEFAULT_THRESHOLDS: dict[str, float] = {
    # Aggregated over every case.
    "status_accuracy": 0.90,
    "citation_accuracy": 0.90,
    "faithfulness": 0.95,
    "answer_correctness": 0.50,
    "answer_relevancy": 0.45,
    "language_accuracy": 0.90,
    # Answerable cases only (context metrics are meaningless for refusals).
    "context_precision": 0.55,
    "context_recall": 0.85,
    "retrieval_hit": 0.90,
    # Unanswerable cases only.
    "refusal_accuracy": 1.00,
}

CONTEXT_COVERAGE = 0.65


# --------------------------------------------------------------------------- data
def load_cases(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise SystemExit(f"Dataset not found: {path}")
    cases: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            line = line.strip()
            if not line or line.startswith("//"):
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError as exc:
                raise SystemExit(f"Invalid JSON on {path}:{line_number}: {exc}") from exc
            missing = {"id", "question", "docs", "reference_answer"} - payload.keys()
            if missing:
                raise SystemExit(
                    f"Case on {path}:{line_number} is missing fields: {', '.join(sorted(missing))}"
                )
            payload.setdefault("language", "en")
            payload.setdefault("reference_contexts", [])
            payload.setdefault("answerable", True)
            cases.append(payload)
    if not cases:
        raise SystemExit(f"No evaluation cases found in {path}")
    return cases


def build_settings(runtime_dir: Path) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        data_dir=runtime_dir,
        database_url=f"sqlite:///{runtime_dir / 'eval.db'}",
        embedding_provider="hashing",
        reranker_provider="heuristic",
        llm_provider="fake",
        ocr_enabled=False,
        langfuse_public_key="",
        langfuse_secret_key="",
        refine_max_iterations=1,
    )


# ------------------------------------------------------------------------ metrics
def content_tokens(text: str) -> list[str]:
    return tokenize(text or "")


def token_f1(prediction: str, reference: str) -> float:
    predicted = content_tokens(prediction)
    expected = content_tokens(reference)
    if not predicted or not expected:
        return 0.0
    overlap = Counter(predicted) & Counter(expected)
    shared = sum(overlap.values())
    if shared == 0:
        return 0.0
    precision = shared / len(predicted)
    recall = shared / len(expected)
    return round(2 * precision * recall / (precision + recall), 4)


def coverage(reference: str, candidate: str) -> float:
    """Fraction of reference content tokens that appear in the candidate."""
    expected = set(content_tokens(reference))
    if not expected:
        return 0.0
    found = set(content_tokens(candidate))
    return round(len(expected & found) / len(expected), 4)


def concept_units(text: str) -> set[str]:
    """Language-neutral content units using the bilingual concept lexicon.

    Gold answers and retrieved evidence may be written in different languages
    (the mixed-policy case is a real example). Mapping surface forms to concept
    keys lets correctness reward "notify/إبلاغ" as the same finding.
    """
    units: set[str] = set()
    for token in content_tokens(text):
        canonical = canonical_concept(token)
        units.add(f"concept:{canonical}" if canonical else f"token:{token}")
    return units


def concept_recall(reference: str, candidate: str) -> float:
    expected = concept_units(reference)
    if not expected:
        return 0.0
    found = concept_units(candidate)
    return round(len(expected & found) / len(expected), 4)


def cosine(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = sum(a * a for a in left) ** 0.5
    right_norm = sum(b * b for b in right) ** 0.5
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return round(max(0.0, min(1.0, dot / (left_norm * right_norm))), 4)


def relevance_of_chunk(chunk_text: str, case: dict[str, Any]) -> float:
    """Best lexical coverage of any reference passage (or the answer)."""
    references = [case.get("reference_answer") or "", *(case.get("reference_contexts") or [])]
    return max((coverage(reference, chunk_text) for reference in references if reference), default=0.0)


def average_precision(relevances: list[float], threshold: float = CONTEXT_COVERAGE) -> float:
    if not relevances:
        return 0.0
    hits = 0
    precision_sum = 0.0
    for rank, relevance in enumerate(relevances, start=1):
        if relevance >= threshold:
            hits += 1
            precision_sum += hits / rank
    if hits == 0:
        return 0.0
    return round(precision_sum / hits, 4)


def context_recall(chunks: list[str], case: dict[str, Any]) -> float:
    references = [ref for ref in (case.get("reference_contexts") or []) if ref]
    if not references:
        references = [case.get("reference_answer") or ""]
    references = [ref for ref in references if ref]
    if not references:
        return 0.0
    hits = sum(
        1
        for reference in references
        if any(coverage(reference, chunk) >= CONTEXT_COVERAGE for chunk in chunks)
    )
    return round(hits / len(references), 4)


def answer_text(response: Any) -> str:
    """Build the answer the agent effectively asserts, including quotes."""
    pieces = [response.summary or ""]
    for finding in response.findings:
        if finding.rationale:
            pieces.append(finding.rationale)
    for citation in response.citations:
        if citation.quote:
            pieces.append(citation.quote)
    return " ".join(piece for piece in pieces if piece).strip()


def cited_quote_support(response: Any, chunks_by_id: dict[str, str]) -> float:
    citations = response.citations
    if not citations:
        return 0.0
    supported = 0
    for citation in citations:
        source = chunks_by_id.get(citation.chunk_id)
        if source and quote_support_ratio(citation.quote, source) >= 0.65:
            supported += 1
    return round(supported / len(citations), 4)


def expected_doc_ids(case: dict[str, Any], doc_map: dict[str, str]) -> set[str]:
    return {doc_map[name] for name in case.get("docs") or [] if name in doc_map}


def score_case(
    case: dict[str, Any],
    response: Any,
    chunks_by_id: dict[str, str],
    doc_map: dict[str, str],
    embedder: Any,
) -> dict[str, Any]:
    answerable = bool(case.get("answerable", True))
    trace = response.retrieval_trace or {}
    reranked = trace.get("reranked") or []
    contexts = [chunks_by_id[item["chunk_id"]] for item in reranked if item.get("chunk_id") in chunks_by_id]
    relevances = [relevance_of_chunk(text, case) for text in contexts]

    decided = response.status == "verified"
    findings = response.findings
    citations = response.citations
    support_ratio = float(response.grounding.support_ratio or 0.0)
    if response.grounding.checked_citations:
        faithfulness = support_ratio
    else:
        faithfulness = 1.0 if not decided else 0.0

    if answerable:
        status_ok = decided and bool(citations) and bool(findings)
    else:
        # A refusal may still cite the closest policy clause as context; what
        # matters is that it does not assert a verified compliance claim.
        status_ok = not decided

    citation_ok = status_ok
    expected_docs = expected_doc_ids(case, doc_map)
    if citations and expected_docs:
        citation_ok = citation_ok and all(citation.doc_id in expected_docs for citation in citations)

    generated = answer_text(response)
    question = case.get("question") or ""
    reference_answer = case.get("reference_answer") or ""
    # The deterministic hashing embedder is lexical, so pair it with the
    # bilingual concept lexicon to approximate semantic answer relevance.
    answer_similarity = max(
        cosine(embedder.embed_query(generated or question), embedder.embed_query(question)),
        concept_recall(question, generated),
    )
    if not answerable and status_ok:
        # A correct refusal directly addresses the question; refusal quality is
        # graded separately by refusal_accuracy.
        answer_similarity = max(answer_similarity, 0.9)
    lexical_correctness = token_f1(generated, reference_answer)
    conceptual_correctness = concept_recall(reference_answer, generated)
    correctness = max(lexical_correctness, conceptual_correctness)

    metrics: dict[str, float] = {
        "faithfulness": round(faithfulness, 4),
        "answer_relevancy": round(answer_similarity, 4),
        "answer_correctness": round(correctness, 4),
        "lexical_correctness": lexical_correctness,
        "context_precision": average_precision(relevances),
        "context_recall": context_recall(contexts, case),
        "retrieval_hit": 1.0 if any(value >= CONTEXT_COVERAGE for value in relevances) else 0.0,
        "citation_accuracy": 1.0 if citation_ok else 0.0,
        "status_accuracy": 1.0 if status_ok else 0.0,
        "refusal_accuracy": (1.0 if status_ok else 0.0) if not answerable else None,
        "language_accuracy": 1.0 if response.language == case.get("language") else 0.0,
        "quote_support": cited_quote_support(response, chunks_by_id),
    }
    metrics = {key: value for key, value in metrics.items() if value is not None}

    return {
        "id": case["id"],
        "language": response.language,
        "answerable": answerable,
        "status": response.status,
        "expected_status": "verified" if answerable else "insufficient_evidence",
        "metrics": metrics,
        "answer": generated[:900],
        "context_texts": contexts,
        "citations": len(citations),
        "findings": len(findings),
        "contexts": len(contexts),
        "latency_ms": response.latency_ms,
        "retrieval": {
            "counts": trace.get("counts") or {},
            "top": [
                {
                    "chunk_id": item.get("chunk_id"),
                    "score": item.get("score"),
                    "relevance": round(relevance, 3),
                }
                for item, relevance in zip(reranked[:5], relevances[:5])
            ],
        },
    }


def mean(values: Iterable[float]) -> float:
    values = list(values)
    if not values:
        return 0.0
    return round(sum(values) / len(values), 4)


def aggregate(records: list[dict[str, Any]]) -> dict[str, Any]:
    answerable = [record for record in records if record["answerable"]]
    unanswerable = [record for record in records if not record["answerable"]]

    def collect(rows: list[dict[str, Any]], metric: str) -> list[float]:
        return [row["metrics"][metric] for row in rows if metric in row["metrics"]]

    overall = {
        "status_accuracy": mean(collect(records, "status_accuracy")),
        "citation_accuracy": mean(collect(records, "citation_accuracy")),
        "faithfulness": mean(collect(records, "faithfulness")),
        "answer_correctness": mean(collect(records, "answer_correctness")),
        "answer_relevancy": mean(collect(records, "answer_relevancy")),
        "language_accuracy": mean(collect(records, "language_accuracy")),
        "quote_support": mean(collect(records, "quote_support")),
        "case_count": len(records),
    }
    answerable_metrics = {
        "context_precision": mean(collect(answerable, "context_precision")),
        "context_recall": mean(collect(answerable, "context_recall")),
        "retrieval_hit": mean(collect(answerable, "retrieval_hit")),
        "status_accuracy": mean(collect(answerable, "status_accuracy")),
        "case_count": len(answerable),
    }
    unanswerable_metrics = {
        "refusal_accuracy": mean(collect(unanswerable, "refusal_accuracy")),
        "status_accuracy": mean(collect(unanswerable, "status_accuracy")),
        "case_count": len(unanswerable),
    }
    by_language: dict[str, dict[str, Any]] = {}
    for language in sorted({record["language"] for record in records}):
        rows = [record for record in records if record["language"] == language]
        by_language[language] = {
            "status_accuracy": mean(collect(rows, "status_accuracy")),
            "faithfulness": mean(collect(rows, "faithfulness")),
            "answer_correctness": mean(collect(rows, "answer_correctness")),
            "context_recall": mean(collect(rows, "context_recall")),
            "case_count": len(rows),
        }
    return {
        "overall": overall,
        "answerable": answerable_metrics,
        "unanswerable": unanswerable_metrics,
        "by_language": by_language,
    }


def threshold_results(aggregate_payload: dict[str, Any], thresholds: dict[str, float]) -> dict[str, Any]:
    observed = {
        **aggregate_payload["overall"],
        **{key: value for key, value in aggregate_payload["answerable"].items() if key != "case_count"},
        **{key: value for key, value in aggregate_payload["unanswerable"].items() if key != "case_count"},
    }
    checks: dict[str, Any] = {}
    for metric, minimum in thresholds.items():
        actual = observed.get(metric)
        if actual is None:
            continue
        checks[metric] = {
            "value": actual,
            "min": minimum,
            "passed": actual + 1e-9 >= minimum,
        }
    return {"checks": checks, "passed": all(check["passed"] for check in checks.values())}


# ---------------------------------------------------------------------- execution
class EvaluationRunner:
    def __init__(self, settings: Settings, fixtures: Path):
        self.settings = settings
        self.fixtures = fixtures
        self.runtime = Runtime(settings)
        if not self.runtime.ensure_initialized():
            raise SystemExit(f"Runtime initialisation failed: {self.runtime.init_error}")
        self.doc_map: dict[str, str] = {}

    def ingest_fixtures(self, filenames: Iterable[str]) -> None:
        for filename in sorted(set(filenames)):
            source = self.fixtures / filename
            if not source.exists():
                raise SystemExit(f"Fixture not found: {source}")
            result = self.runtime.ingestion.ingest_upload(
                source.name, source.read_bytes(), "text/plain"
            )
            self.doc_map[filename] = result["document"]["id"]
            LOGGER.info(
                "Ingested %s -> %s (%s chunks)",
                filename,
                result["document"]["id"][:8],
                result["document"]["chunk_count"],
            )

    def run(self, cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for index, case in enumerate(cases, start=1):
            started = time.perf_counter()
            doc_ids = expected_doc_ids(case, self.doc_map)
            missing = [name for name in case["docs"] if name not in self.doc_map]
            if missing:
                raise SystemExit(f"Case {case['id']} references unknown docs: {missing}")
            response = self.runtime.compliance.evaluate(
                case["question"],
                doc_ids=sorted(doc_ids),
                thread_id=f"eval-{case['id']}",
            )
            chunks_by_id: dict[str, str] = {}
            for item in (response.retrieval_trace or {}).get("reranked") or []:
                chunk = self.runtime.store.get_chunk(item["chunk_id"])
                if chunk:
                    chunks_by_id[item["chunk_id"]] = chunk["text"]
            record = score_case(
                case, response, chunks_by_id, self.doc_map, self.runtime.embedder
            )
            record["elapsed_ms"] = int((time.perf_counter() - started) * 1000)
            records.append(record)
            LOGGER.info(
                "[%d/%d] %-24s lang=%-5s status=%-22s status_acc=%.2f ctx_recall=%.2f ans_f1=%.2f",
                index,
                len(cases),
                case["id"],
                response.language,
                response.status,
                record["metrics"].get("status_accuracy", 0.0),
                record["metrics"].get("context_recall", 0.0),
                record["metrics"].get("answer_correctness", 0.0),
            )
        return records

    def close(self) -> None:
        self.runtime.close()


# ------------------------------------------------------------------------- ragas
def run_ragas(
    cases: list[dict[str, Any]],
    records: list[dict[str, Any]],
    settings: Settings,
) -> dict[str, Any]:
    try:
        from datasets import Dataset
        from langchain_openai import ChatOpenAI, OpenAIEmbeddings
        from ragas import evaluate
        from ragas.embeddings import LangchainEmbeddingsWrapper
        from ragas.llms import LangchainLLMWrapper
        from ragas.metrics import answer_relevancy, context_precision, context_recall, faithfulness
    except ImportError as exc:  # pragma: no cover - optional extras
        raise SystemExit(
            "RAGAS mode requires optional dependencies. Install with "
            "`pip install '.[eval]'` and set OPENAI_API_KEY/OPENAI_BASE_URL. "
            f"Missing: {exc}"
        ) from exc

    import os

    api_key = os.environ.get("OPENAI_API_KEY") or settings.llm_api_key
    if not api_key:
        raise SystemExit("RAGAS mode needs OPENAI_API_KEY (or LLM_API_KEY) for metric LLM calls.")
    base_url = os.environ.get("OPENAI_BASE_URL") or settings.llm_base_url
    model = os.environ.get("RAGAS_MODEL", "gpt-4o-mini")

    samples: list[dict[str, Any]] = []
    by_id = {record["id"]: record for record in records}
    for case in cases:
        if not case.get("answerable", True):
            continue
        record = by_id[case["id"]]
        samples.append(
            {
                "question": case["question"],
                "answer": record["answer"],
                "contexts": record.get("context_texts") or [],
                "ground_truth": case.get("reference_answer") or "",
            }
        )
    if not samples:
        raise SystemExit("RAGAS mode requires at least one answerable case.")

    dataset = Dataset.from_dict(
        {key: [sample[key] for sample in samples] for key in samples[0]}
    )
    llm = LangchainLLMWrapper(ChatOpenAI(model=model, api_key=api_key, base_url=base_url, temperature=0))
    embeddings = LangchainEmbeddingsWrapper(
        OpenAIEmbeddings(model="text-embedding-3-small", api_key=api_key, base_url=base_url)
    )
    result = evaluate(
        dataset,
        metrics=[faithfulness, answer_relevancy, context_precision, context_recall],
        llm=llm,
        embeddings=embeddings,
    )
    frame = result.to_pandas()
    scores: dict[str, float] = {}
    for column in frame.columns:
        if column in ("question", "answer", "contexts", "ground_truth"):
            continue
        try:
            scores[column] = round(float(frame[column].mean()), 4)
        except (TypeError, ValueError):
            continue
    return {"scores": scores, "sample_count": len(samples)}


# --------------------------------------------------------------------------- cli
def print_summary(report: dict[str, Any]) -> None:
    aggregate_payload = report["aggregate"]
    overall = aggregate_payload["overall"]
    answerable = aggregate_payload["answerable"]
    unanswerable = aggregate_payload["unanswerable"]

    print()
    print("=" * 74)
    print(f"Sanad bilingual compliance evaluation  ({report['mode']} mode)")
    print("=" * 74)
    header = f"{'case':<24} {'lang':<6} {'status':<22} {'stat':>5} {'ctxR':>5} {'ansF1':>6} {'lat':>6}"
    print(header)
    print("-" * 74)
    for record in report["cases"]:
        metrics = record["metrics"]
        print(
            f"{record['id']:<24} {record['language']:<6} {record['status']:<22} "
            f"{metrics.get('status_accuracy', 0.0):>5.2f} "
            f"{metrics.get('context_recall', 0.0):>5.2f} "
            f"{metrics.get('answer_correctness', 0.0):>6.2f} "
            f"{record.get('latency_ms', 0):>6}"
        )
    print("-" * 74)
    print(
        "overall       "
        f"status={overall['status_accuracy']:.2f} "
        f"citation={overall['citation_accuracy']:.2f} "
        f"faith={overall['faithfulness']:.2f} "
        f"ansF1={overall['answer_correctness']:.2f} "
        f"relevancy={overall['answer_relevancy']:.2f} "
        f"lang={overall['language_accuracy']:.2f}"
    )
    print(
        "answerable    "
        f"ctx_precision={answerable['context_precision']:.2f} "
        f"ctx_recall={answerable['context_recall']:.2f} "
        f"hit={answerable['retrieval_hit']:.2f} "
        f"status={answerable['status_accuracy']:.2f}"
    )
    print(
        "unanswerable  "
        f"refusal={unanswerable['refusal_accuracy']:.2f} "
        f"status={unanswerable['status_accuracy']:.2f}"
    )
    checks = report["thresholds"]["checks"]
    print("-" * 74)
    for metric, check in checks.items():
        marker = "PASS" if check["passed"] else "FAIL"
        print(f"  [{marker}] {metric:<20} {check['value']:>6.3f} (min {check['min']:.2f})")
    print("-" * 74)
    print(f"RESULT: {'PASS' if report['thresholds']['passed'] else 'FAIL'}")
    print(f"JSON:   {report['output']}")
    print("=" * 74)


def parse_thresholds(args: argparse.Namespace) -> dict[str, float]:
    thresholds = dict(DEFAULT_THRESHOLDS)
    overrides = {
        "status_accuracy": args.min_status_accuracy,
        "faithfulness": args.min_faithfulness,
        "answer_correctness": args.min_answer_correctness,
        "context_precision": args.min_context_precision,
        "context_recall": args.min_context_recall,
    }
    for key, value in overrides.items():
        if value is not None:
            thresholds[key] = value
    return thresholds


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--fixtures", type=Path, default=DEFAULT_FIXTURES)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--mode", choices=("offline", "ragas", "auto"), default="offline")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero when a threshold fails.")
    parser.add_argument("--min-status-accuracy", type=float)
    parser.add_argument("--min-faithfulness", type=float)
    parser.add_argument("--min-answer-correctness", type=float)
    parser.add_argument("--min-context-precision", type=float)
    parser.add_argument("--min-context-recall", type=float)
    parser.add_argument("--keep-runtime", action="store_true", help="Keep the temporary SQLite runtime.")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)-7s %(message)s",
    )

    cases = load_cases(args.dataset)
    runtime_dir = PROJECT_ROOT / ".eval-runtime"
    if runtime_dir.exists():
        shutil.rmtree(runtime_dir)
    runtime_dir.mkdir(parents=True)
    temporary = None
    if not args.keep_runtime:
        temporary = tempfile.mkdtemp(prefix="sanad-eval-")
        runtime_dir = Path(temporary)

    settings = build_settings(runtime_dir)
    runner = EvaluationRunner(settings, args.fixtures)
    started = time.perf_counter()
    try:
        runner.ingest_fixtures(name for case in cases for name in case["docs"])
        records = runner.run(cases)
    finally:
        runner.close()
    elapsed = round(time.perf_counter() - started, 2)

    aggregate_payload = aggregate(records)
    thresholds = parse_thresholds(args)
    report: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": args.mode,
        "dataset": str(args.dataset),
        "fixtures": str(args.fixtures),
        "duration_s": elapsed,
        "config": {
            "embedding": runner.runtime.embedder.name,
            "reranker": runner.runtime.reranker.name,
            "llm": runner.runtime.llm.name,
            "vector_backend": settings.vector_backend,
            "refine_max_iterations": settings.refine_max_iterations,
        },
        "aggregate": aggregate_payload,
        "cases": records,
        "thresholds": threshold_results(aggregate_payload, thresholds),
    }
    report["output"] = str(args.output)

    if args.mode in ("ragas", "auto"):
        try:
            report["ragas"] = run_ragas(cases, records, settings)
        except SystemExit:
            if args.mode == "ragas":
                raise
            LOGGER.warning("RAGAS unavailable; offline metrics only.")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print_summary(report)

    if temporary:
        shutil.rmtree(temporary, ignore_errors=True)
    if args.strict and not report["thresholds"]["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
