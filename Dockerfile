# syntax=docker/dockerfile:1
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/backend \
    DATA_DIR=/data

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        curl \
        fonts-noto-core \
        libgomp1 \
        tesseract-ocr \
        tesseract-ocr-ara \
        tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Add `ml` for E5 + cross-encoder, or `docling` for the optional parser.
ARG INSTALL_EXTRAS=postgres,ocr

COPY pyproject.toml README.md ./
COPY backend ./backend

RUN python -m pip install --upgrade pip \
    && pip install ".[${INSTALL_EXTRAS}]"

COPY eval ./eval
COPY scripts ./scripts
COPY samples/corpus ./samples/corpus

RUN groupadd --gid 10001 sanad \
    && useradd --uid 10001 --gid sanad --create-home sanad \
    && mkdir -p /data \
    && chown -R sanad:sanad /app /data

USER sanad

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/health || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
