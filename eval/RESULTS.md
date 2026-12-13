# Offline evaluation results

Run the benchmark from the repository root:

```bash
PYTHONPATH=backend .venv/bin/python eval/run_ragas.py --mode offline --output /tmp/sanad-eval.json
```

## Recorded run

- **Run date:** 2026-12-13
- **Environment:** Apple M4, macOS (arm64), Python 3.12.3
- **Dataset:** `eval/datasets/bilingual_compliance.jsonl` — 10 cases: 4 English, 3 Arabic, and 3 mixed or cross-language cases; 8 answerable and 2 unanswerable
- **Runtime:** SQLite, deterministic multilingual hashing embeddings, heuristic lexical/dense reranker, extractive fake LLM, one maximum refinement iteration
- **End-to-end harness duration:** 0.26 s, including fixture ingestion
- **Per-case evaluation latency:** 6.5 ms median; 12 ms p95 across 10 cases

| Metric | Result | Evaluation scope |
| --- | ---: | --- |
| Status accuracy | 100% | All 10 cases |
| Citation accuracy | 100% | All 10 cases |
| Faithfulness | 100% | All 10 cases |
| Language accuracy | 100% | All 10 cases |
| Answer correctness (token F1) | 72.5% | All 10 cases |
| Answer relevancy | 80.6% | All 10 cases |
| Context precision | 100% | 8 answerable cases |
| Context recall | 93.8% | 8 answerable cases |
| Retrieval hit rate | 100% | 8 answerable cases |
| Refusal accuracy | 100% | 2 unanswerable cases |

All configured offline evaluation thresholds passed in this run.

## Interpretation

This is a small functional quality check over a hand-authored, synthetic
dataset, not a broad measurement of real-world compliance accuracy. The latency
figures describe a local deterministic pipeline with a fake LLM; they exclude
external model/API latency and do not establish production throughput or
concurrency performance. Results can vary with hardware and code changes.
