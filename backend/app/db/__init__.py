from __future__ import annotations

import logging

from app.config import Settings
from app.db.base import Store
from app.db.postgres_store import PostgresStore
from app.db.sqlite_store import SQLiteStore, sqlite_path_from_url

logger = logging.getLogger(__name__)


def create_store(settings: Settings) -> Store:
    dim = settings.resolved_embedding_dim
    if settings.is_postgres:
        logger.info("Using PostgreSQL + pgvector store")
        return PostgresStore(settings.database_url, embedding_dim=dim)
    path = sqlite_path_from_url(settings.database_url, settings.data_dir / "sanad.db")
    logger.info("Using SQLite store at %s", path)
    return SQLiteStore(path, embedding_dim=dim)
