from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Environment-driven configuration. No secrets are ever hardcoded."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Sanad Bilingual Compliance Agent"
    app_env: Literal["local", "test", "production"] = "local"
    api_prefix: str = "/api/v1"
    log_level: str = "INFO"

    # Storage -----------------------------------------------------------------
    data_dir: Path = PROJECT_ROOT / "data"
    database_url: str = f"sqlite:///{PROJECT_ROOT / 'data' / 'sanad.db'}"
    vector_backend: Literal["auto", "sqlite", "postgres"] = "auto"
    checkpoint_backend: Literal["sqlite", "postgres"] = "sqlite"
    checkpoint_db_url: str | None = None
    max_upload_mb: int = 25

    # Parsing -----------------------------------------------------------------
    parser: Literal["pymupdf", "docling"] = "pymupdf"
    ocr_enabled: bool = True
    ocr_engine: Literal["auto", "paddle", "tesseract"] = "auto"
    ocr_min_chars: int = 40
    ocr_dpi: int = 300
    preview_dpi: int = 144
    chunk_target_chars: int = 700
    chunk_max_chars: int = 1100
    chunk_overlap_chars: int = 90

    # Embeddings --------------------------------------------------------------
    embedding_provider: Literal["auto", "e5", "hashing"] = "auto"
    embedding_model: str = "intfloat/multilingual-e5-large"
    embedding_dim: int = 1024
    embedding_batch_size: int = 32
    embedding_device: str | None = None

    # Retrieval ---------------------------------------------------------------
    reranker_provider: Literal["auto", "cross-encoder", "heuristic"] = "auto"
    reranker_model: str = "BAAI/bge-reranker-v2-m3"
    retrieval_top_k: int = 24
    retrieval_final_k: int = 8
    rrf_k: int = 60

    # LLM ---------------------------------------------------------------------
    llm_provider: Literal["deepseek", "openai", "vllm", "gemini", "fake", "auto"] = "deepseek"
    llm_base_url: str = "https://api.deepseek.com/v1"
    llm_api_key: str = ""
    llm_model: str = "deepseek-chat"
    llm_temperature: float = 0.1
    llm_timeout_s: float = 60.0
    llm_max_tokens: int = 2000
    llm_max_context_chars: int = 24_000
    refine_max_iterations: int = 1

    # Observability -----------------------------------------------------------
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"
    langfuse_enabled: bool = True

    # API ---------------------------------------------------------------------
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    request_id_header: str = "X-Request-Id"
    trace_id_header: str = "X-Trace-Id"

    @field_validator("data_dir", mode="before")
    @classmethod
    def _expand_data_dir(cls, value: object) -> object:
        if isinstance(value, str):
            return Path(os.path.expanduser(os.path.expandvars(value))).resolve()
        return value

    @field_validator("cors_origins")
    @classmethod
    def _strip_origins(cls, value: str) -> str:
        return ",".join(part.strip() for part in value.split(",") if part.strip())

    @model_validator(mode="after")
    def _infer_backend(self) -> "Settings":
        if self.vector_backend == "auto":
            backend = "postgres" if self.database_url.startswith("postgres") else "sqlite"
            object.__setattr__(self, "vector_backend", backend)
        if self.embedding_dim <= 0:
            raise ValueError("embedding_dim must be positive")
        return self

    @property
    def resolved_embedding_dim(self) -> int:
        if self.embedding_provider in ("auto", "e5") and "base" in self.embedding_model:
            return 768
        return self.embedding_dim

    @property
    def is_postgres(self) -> bool:
        return self.vector_backend == "postgres"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def checkpoints_path(self) -> Path:
        return self.data_dir / "checkpoints.sqlite"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin for origin in self.cors_origins.split(",") if origin]

    @property
    def llm_configured(self) -> bool:
        if self.llm_provider == "fake":
            return False
        if self.llm_provider == "vllm":
            return bool(self.llm_base_url)
        return bool(self.llm_api_key)

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.uploads_dir.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()
