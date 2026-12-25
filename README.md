# Sanad · سند

Arabic and English compliance review for policy documents. Upload policies, ask a compliance question, and get findings that quote the exact clause they came from, with the document, page and highlighted passage attached. If the documents don't support an answer, Sanad says there isn't enough evidence instead of making one up.

![Sanad review workspace](docs/screenshots/workspace-desktop.png)

## What it does

- Handles Arabic, English and mixed-language documents, including right-to-left text and page previews.
- Every finding is tied to a retrieved quote and page. Answers that can't be verified are marked `unclear`.
- Hybrid retrieval (dense plus lexical, then reranking) feeding a small LangGraph workflow that can refine the search once.
- Runs without API keys using SQLite, hashing embeddings and a deterministic reranker. PostgreSQL 16 with pgvector is supported for production use.

## Stack

FastAPI backend, Next.js review desk, and SQLite or PostgreSQL 16 + pgvector for storage. Deployment files for Docker Compose, AWS EC2 and Azure Container Apps are included.

## Run locally

You need Python 3.12+ and Node 20.9+.

```bash
cp .env.example .env
make setup        # creates .venv and installs backend + frontend dependencies
make seed         # loads the fictional demo corpus and runs example reviews
```

Then start both servers in separate terminals:

```bash
make backend      # FastAPI on http://localhost:8000
make frontend     # Next.js on http://localhost:3000
```

Open http://localhost:3000. API docs are at http://localhost:8000/docs.

With Docker:

```bash
cp .env.example .env
docker compose up -d --build
```

## Tests

```bash
make test     # pytest suite
make eval     # offline evaluation with strict thresholds
```

The `samples/` folder has a synthetic policy suite for the fictional Nour Financial Group. See [`samples/README.md`](samples/README.md) for the files and demo questions.

A longer write-up covering the architecture, evaluation numbers, API and deployment is in [`README.full.md`](README.full.md).
