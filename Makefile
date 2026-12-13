PYTHON ?= .venv/bin/python
PIP ?= .venv/bin/pip
PYTEST ?= .venv/bin/pytest
NPM ?= npm

.PHONY: help setup test eval eval-ragas samples seed seed-reset backend frontend build docker-up docker-down clean

help:
	@echo "Sanad bilingual compliance review"
	@echo ""
	@echo "  make setup       Create .venv and install dev dependencies"
	@echo "  make test        Run the pytest suite"
	@echo "  make eval        Run offline RAGAS-proxy evaluation (strict)"
	@echo "  make eval-ragas  Run official RAGAS metrics (needs .[eval] + API key)"
	@echo "  make samples     Regenerate the fictional demo corpus"
	@echo "  make seed        Ingest the demo corpus and run example reviews"
	@echo "  make seed-reset  Reset local documents, re-ingest, and run examples"
	@echo "  make backend     Run FastAPI with reload on :8000"
	@echo "  make frontend    Run the Next.js dev server on :3000"
	@echo "  make build       Production frontend build"
	@echo "  make docker-up   Build and start the Compose stack"
	@echo "  make docker-down Stop the Compose stack"

setup:
	python3.12 -m venv .venv
	$(PIP) install --upgrade pip
	$(PIP) install -e ".[dev,postgres,ocr]"
	cd frontend && $(NPM) install

test:
	PYTHONPATH=backend $(PYTEST) -q -p no:warnings

eval:
	PYTHONPATH=backend $(PYTHON) eval/run_ragas.py --strict

eval-ragas:
	PYTHONPATH=backend $(PYTHON) eval/run_ragas.py --mode ragas --strict

samples:
	PYTHONPATH=backend $(PYTHON) scripts/make_demo_corpus.py

seed:
	PYTHONPATH=backend $(PYTHON) scripts/seed_demo.py

seed-reset:
	PYTHONPATH=backend $(PYTHON) scripts/seed_demo.py --reset

backend:
	PYTHONPATH=backend .venv/bin/uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

frontend:
	cd frontend && $(NPM) run dev

build:
	cd frontend && $(NPM) run build

docker-up:
	docker compose up -d --build

docker-down:
	docker compose down

clean:
	rm -rf .pytest_cache .ruff_cache eval/results data
	rm -rf frontend/.next frontend/out
