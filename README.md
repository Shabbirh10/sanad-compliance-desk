# Sanad

**Live Demo:** [sanad-compliance-desk.vercel.app](https://sanad-compliance-desk.vercel.app) · **API:** [sanad-backend-0y1a.onrender.com/health](https://sanad-backend-0y1a.onrender.com/health) *(free tier — first request after idle may take ~50s to wake)*

Arabic and English compliance review for policy documents. Ask a compliance question and get findings that quote the exact clause they came from, with the document, page and highlighted passage. If the documents don't support an answer, it says so instead of making one up.

![Sanad review workspace](docs/screenshots/workspace-desktop.png)

FastAPI backend and Next.js review desk, with hybrid retrieval and a small LangGraph workflow. Runs offline on SQLite with no API keys; PostgreSQL + pgvector is supported too.

## Run it

Needs Python 3.12+ and Node 20.9+.

```bash
cp .env.example .env
make setup
make seed
make backend     # http://localhost:8000
make frontend    # http://localhost:3000
```

Run the last two in separate terminals. Tests: `make test`. Eval: `make eval`. Docker: `docker compose up -d --build`.

The demo documents in `samples/` are fictional. `README.full.md` has the longer write-up with architecture and evaluation details.
