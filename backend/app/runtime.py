from __future__ import annotations

import logging
import threading
from typing import Any

from app.agent.graph import CheckpointManager, ComplianceAgent, create_checkpointer
from app.agent.nodes import ComplianceNodes
from app.config import Settings
from app.db import create_store
from app.db.base import Store
from app.embeddings.factory import create_embedder
from app.embeddings.rerank_factory import create_reranker
from app.llm.factory import create_llm
from app.observability.tracing import Tracer
from app.retrieval.hybrid import HybridSearcher
from app.services.compliance import ComplianceService
from app.services.ingestion import IngestionService

logger = logging.getLogger(__name__)


class Runtime:
    """Lazily initialised application graph of services.

    Initialisation failures are captured so ``/health`` can report a degraded
    service instead of crashing the process at import time.
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        self._lock = threading.RLock()
        self.initialized = False
        self.init_error: str | None = None
        self.tracer: Tracer | None = None
        self.store: Store | None = None
        self.embedder: Any = None
        self.reranker: Any = None
        self.llm: Any = None
        self.searcher: HybridSearcher | None = None
        self.nodes: ComplianceNodes | None = None
        self.checkpoints: CheckpointManager | None = None
        self.agent: ComplianceAgent | None = None
        self.ingestion: IngestionService | None = None
        self.compliance: ComplianceService | None = None

    def ensure_initialized(self) -> bool:
        if self.initialized:
            return True
        with self._lock:
            if self.initialized:
                return True
            try:
                self.settings.ensure_dirs()
                self.tracer = Tracer(self.settings)
                self.store = create_store(self.settings)
                self.embedder = create_embedder(self.settings)
                self.reranker = create_reranker(self.settings)
                self.llm = create_llm(self.settings)
                self.searcher = HybridSearcher(
                    self.store, self.embedder, self.reranker, self.settings
                )
                self.nodes = ComplianceNodes(
                    self.searcher, self.llm, self.settings, self.tracer
                )
                self.checkpoints = create_checkpointer(self.settings)
                self.agent = ComplianceAgent(self.nodes, self.checkpoints.saver, self.settings)
                self.ingestion = IngestionService(
                    self.settings, self.store, self.embedder, self.tracer
                )
                self.compliance = ComplianceService(
                    self.settings, self.store, self.agent, self.tracer
                )
                self.initialized = True
                self.init_error = None
                logger.info(
                    "Runtime ready (db=%s, embedder=%s, reranker=%s, llm=%s)",
                    self.store.backend,
                    self.embedder.name,
                    self.reranker.name,
                    self.llm.name,
                )
            except Exception as exc:  # pragma: no cover - environment dependent
                self.init_error = f"{type(exc).__name__}: {exc}"
                logger.exception("Runtime initialisation failed")
            return self.initialized

    def require(self) -> "Runtime":
        if not self.initialized:
            self.ensure_initialized()
        if not self.initialized or self.init_error:
            raise RuntimeError(self.init_error or "Runtime is not initialised")
        return self

    def health(self) -> dict[str, Any]:
        if not self.initialized and not self.init_error:
            self.ensure_initialized()
        db = self.store.health() if self.store is not None else {
            "ok": False,
            "error": self.init_error or "store not initialised",
        }
        vector_ok = bool(db.get("ok"))
        checks: dict[str, Any] = {
            "database": db,
            "vector": {
                "ok": vector_ok,
                "backend": self.settings.vector_backend,
                "embedding_dim": self.settings.resolved_embedding_dim,
                "index": db.get("vector_index"),
            },
            "checkpointer": {
                "ok": self.checkpoints is not None,
                "backend": self.settings.checkpoint_backend,
            },
            "tracing": {
                "ok": True,
                "enabled": bool(self.tracer and self.tracer.enabled),
            },
        }
        warnings: list[str] = []
        if self.embedder is not None:
            checks["embedder"] = {
                "ok": True,
                "provider": self.embedder.name,
                "dim": self.embedder.dim,
                "mode": "hashing-fallback" if "hashing" in self.embedder.name else "model",
            }
            if "hashing" in self.embedder.name:
                warnings.append("Deterministic hashing embeddings active; install ML extras for E5.")
        else:
            checks["embedder"] = {"ok": False}
        if self.reranker is not None:
            checks["reranker"] = {
                "ok": True,
                "provider": self.reranker.name,
                "mode": "heuristic-fallback" if "heuristic" in self.reranker.name else "cross-encoder",
            }
            if "heuristic" in self.reranker.name:
                warnings.append("Heuristic reranker active; install ML extras for cross-encoder.")
        else:
            checks["reranker"] = {"ok": False}
        if self.llm is not None:
            configured = self.settings.llm_configured
            checks["llm"] = {
                "ok": True,
                "configured": configured,
                "provider": self.settings.llm_provider,
                "model": self.settings.llm_model,
                "client": self.llm.name,
                "fallback": not configured,
            }
            if not configured:
                warnings.append("No LLM API key configured; extractive fallback is active.")
        else:
            checks["llm"] = {"ok": False, "configured": False}
        ready = bool(self.initialized and db.get("ok"))
        status = "ok" if ready else "degraded"
        if self.init_error:
            warnings.append(self.init_error)
        return {
            "status": status,
            "ready": ready,
            "service": self.settings.app_name,
            "environment": self.settings.app_env,
            "checks": checks,
            "warnings": warnings,
        }

    def close(self) -> None:
        if self.checkpoints is not None:
            self.checkpoints.close()
        if self.store is not None:
            try:
                self.store.close()
            except Exception:
                pass
        if self.tracer is not None:
            self.tracer.flush()
            self.tracer.shutdown()
