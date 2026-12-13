# Sanad · سند

**Bilingual Arabic/English compliance review for policy documents.**

Sanad helps reviewers upload Arabic or English policy documents, ask compliance questions, and get structured findings with page-level citations. Every answer is tied to a verified quoted passage. When the documents do not support an answer, Sanad says so instead of inventing one.

## Features

- **Bilingual by design** — Arabic, English, and mixed-language documents are parsed, searched, and displayed with the correct text direction.
- **Evidence-first findings** — every finding includes a verbatim quote, document, page, and bounding box.
- **Page preview** — clicking a citation opens the exact page with the cited clause highlighted.
- **Hybrid search** — dense and lexical retrieval are combined and reranked so the most relevant clauses surface first.
- **Structured results** — findings are labeled `compliant`, `non_compliant`, or `unclear`, with risk, confidence, and evidence status.
- **Runs locally** — no external credentials are required for the demo. A deterministic local fallback keeps the full workflow testable.
- **Production path** — SQLite for local use; PostgreSQL 16 + pgvector for durable hybrid search.

## Stack

| Layer | Technology |
| --- | --- |
| Backend | Python 3.12, FastAPI, Pydantic v2 |
| Frontend | Next.js, TypeScript, Tailwind CSS |
| Storage | SQLite or PostgreSQL 16 + pgvector |
| Documents | PDF, DOCX, Markdown, plain text |
| Retrieval | Dense + lexical search, reciprocal rank fusion, reranking |
| Deployment | Docker Compose, AWS EC2, Azure Container Apps |

## Quick start

Requirements: Python 3.12+, Node 20.9+ (Node 22+ recommended), and optionally Docker.

```bash
cp .env.example .env

# Backend
python3.12 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -e ".[dev]"

# Frontend
cd frontend && npm install && cd ..

# Demo data (fictional Nour Financial Group corpus)
PYTHONPATH=backend .venv/bin/python scripts/seed_demo.py

# Run the API
PYTHONPATH=backend .venv/bin/uvicorn app.main:app --reload --port 8000
```

In a second terminal:

```bash
cd frontend
npm run dev
```

Open **http://localhost:3000**. API documentation is at **http://localhost:8000/docs**, and health is at **http://localhost:8000/health**.

### Make targets

```bash
make setup       # install backend and frontend dependencies
make seed        # load the demo corpus and run example reviews
make seed-reset  # reset local documents, re-ingest, and run examples
make backend     # run the API on :8000
make frontend    # run the UI on :3000
make test        # backend tests
make eval        # offline evaluation with strict thresholds
make samples     # regenerate the fictional demo corpus
make build       # production frontend build
make docker-up   # Docker Compose stack
```

## Evaluation benchmark

The offline evaluation suite scored **10 bilingual cases** (8 answerable and 2
unanswerable) covering English, Arabic, and mixed-language policy questions.
On an Apple M4 with Python 3.12.3, it completed in **0.26 s**. All 10 cases had
correct review status, citation support, and language; answerable-case retrieval
hit rate was **100%**, context recall **93.8%**, and answer correctness **72.5%**.
Both unanswerable cases were correctly marked as insufficient evidence.

Per-question local evaluation latency was **6.5 ms median** and **12 ms p95**
(10 cases; timings are rounded to milliseconds). This is a small local harness
measurement using SQLite, deterministic hashing embeddings, a heuristic
reranker, and an extractive fake LLM. It measures the offline pipeline, not
production model/API latency or concurrent throughput. See
[`eval/RESULTS.md`](eval/RESULTS.md) for the full metric summary and rerun
command.

## Demo data

The repository includes a fictional policy suite for **Nour Financial Group /
مجموعة نور المالية** under [`samples/corpus`](samples/corpus). It contains an
English policy PDF, an Arabic policy PDF, a mixed-language incident-response
PDF, a Markdown retention schedule, a vendor-assessment DOCX, and an Arabic
employee privacy notice.

`make seed` ingests the corpus and runs example reviews in English, Arabic, and
mixed language, including a question the documents cannot answer. The seeder
prints the cited document and page for each result. See
[`samples/README.md`](samples/README.md) for the document list, demo questions,
and a suggested walkthrough.

All names, systems, email addresses, and figures in the corpus are synthetic.
Replace the documents and contact details before using Sanad with real data.

## Docker

```bash
cp .env.example .env
docker compose up -d --build
docker compose ps
```

The stack exposes the UI on `:3000`, the API on `:8000`, and PostgreSQL on `127.0.0.1:5432`. Data is stored in named volumes.

## API

Base path: `/api/v1`. Health and docs are mounted at the service root.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Readiness and component status |
| `POST` | `/api/v1/documents/ingest` | Upload a PDF, DOCX, Markdown, or text file |
| `GET` | `/api/v1/documents` | List documents |
| `GET` | `/api/v1/documents/{id}` | Document details and chunks |
| `GET` | `/api/v1/documents/{id}/pages/{n}` | Page text, layout, and citations |
| `GET` | `/api/v1/documents/{id}/pages/{n}/image` | Rendered page image |
| `POST` | `/api/v1/compliance/evaluate` | Run a compliance review |
| `GET` | `/api/v1/compliance/evaluations/{id}` | Retrieve a saved review |

Example:

```bash
curl -s http://localhost:8000/api/v1/compliance/evaluate \
  -H 'content-type: application/json' \
  -d '{"query":"Within what time must a personal data breach be notified?"}' \
  | python3 -m json.tool
```

## Configuration

All settings are environment-driven. Copy `.env.example` to `.env` and adjust as needed. The defaults use SQLite and require no credentials.

For PostgreSQL, set:

```dotenv
DATABASE_URL=postgresql+psycopg://sanad:sanad@localhost:5432/sanad
VECTOR_BACKEND=postgres
CHECKPOINT_BACKEND=postgres
```

## Tests

```bash
# Backend
PYTHONPATH=backend .venv/bin/pytest -q

# Evaluation
PYTHONPATH=backend .venv/bin/python eval/run_ragas.py --strict

# Frontend
cd frontend && npm run typecheck && npm run build
```

PostgreSQL integration tests run when a database is available:

```bash
docker compose up -d db
TEST_POSTGRES_URL=postgresql://sanad:sanad@localhost:5432/sanad \
  PYTHONPATH=backend .venv/bin/pytest -q -m postgres
```

## Deployment

- **AWS EC2:** use `deploy/ec2-user-data.sh` as user data, set `REPO_URL` and the public URL, then terminate TLS with certbot.
- **Azure Container Apps:** build both images, push them to a registry, and deploy `deploy/azure-container-apps.bicep`.
- **Reverse proxy:** `deploy/nginx.conf` provides a same-origin setup for Compose deployments.

See `.env.example` for the full configuration surface.

## Project layout

```text
backend/       FastAPI service, ingestion, retrieval, review workflow
frontend/      Next.js review desk
eval/          bilingual evaluation dataset and harness
scripts/       demo corpus generator and seeder
samples/       fictional policy suite used by the demo
deploy/        nginx, EC2, and Azure deployment assets
initdb/        PostgreSQL extension bootstrap
```

## License

MIT
