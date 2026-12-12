from __future__ import annotations

import logging
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from langgraph.graph import END, StateGraph

from app.agent.nodes import ComplianceNodes
from app.agent.state import ComplianceState
from app.config import Settings

logger = logging.getLogger(__name__)


@dataclass
class CheckpointManager:
    saver: Any
    connection: Any = None
    _closed: bool = False

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            if self.connection is not None:
                self.connection.close()
        except Exception:
            pass


def create_checkpointer(settings: Settings) -> CheckpointManager:
    settings.ensure_dirs()
    if settings.checkpoint_backend == "postgres":
        dsn = settings.checkpoint_db_url or settings.database_url
        dsn = dsn.replace("postgresql+psycopg://", "postgresql://").replace("postgres://", "postgresql://")
        try:
            import psycopg
            from langgraph.checkpoint.postgres import PostgresSaver  # type: ignore
        except Exception as exc:  # pragma: no cover - optional dependency
            raise RuntimeError(
                "PostgreSQL checkpointing requires psycopg and "
                "langgraph-checkpoint-postgres (pip install '.[postgres]')"
            ) from exc
        connection = psycopg.connect(dsn, autocommit=True)
        saver = PostgresSaver(connection)
        saver.setup()
        logger.info("LangGraph Postgres checkpointer ready")
        return CheckpointManager(saver=saver, connection=connection)

    path = Path(settings.checkpoints_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path), check_same_thread=False)
    from langgraph.checkpoint.sqlite import SqliteSaver

    saver = SqliteSaver(connection)
    saver.setup()
    logger.info("LangGraph SQLite checkpointer ready at %s", path)
    return CheckpointManager(saver=saver, connection=connection)


def build_compliance_graph(nodes: ComplianceNodes, checkpointer: Any) -> Any:
    builder = StateGraph(ComplianceState)
    builder.add_node("classify_and_plan", nodes.classify_and_plan)
    builder.add_node("hybrid_retrieve", nodes.hybrid_retrieve)
    builder.add_node("analyze_compliance", nodes.analyze_compliance)
    builder.add_node("verify_grounding", nodes.verify_grounding)
    builder.set_entry_point("classify_and_plan")
    builder.add_edge("classify_and_plan", "hybrid_retrieve")
    builder.add_edge("hybrid_retrieve", "analyze_compliance")
    builder.add_edge("analyze_compliance", "verify_grounding")
    builder.add_conditional_edges(
        "verify_grounding",
        nodes.route_after_verify,
        {"refine": "hybrid_retrieve", "end": END},
    )
    return builder.compile(checkpointer=checkpointer)


class ComplianceAgent:
    def __init__(self, nodes: ComplianceNodes, checkpointer: Any, settings: Settings):
        self.nodes = nodes
        self.settings = settings
        self.graph = build_compliance_graph(nodes, checkpointer)
        self._lock = threading.Lock()

    def run(
        self,
        query: str,
        *,
        doc_ids: list[str] | None = None,
        thread_id: str = "default",
        trace_id: str | None = None,
    ) -> dict[str, Any]:
        initial: ComplianceState = {
            "query": query,
            "doc_ids": doc_ids or [],
            "thread_id": thread_id,
            "iteration": 0,
            "needs_refinement": False,
            "refinement_terms": [],
            "findings": [],
            "evidence": [],
            "candidates": [],
            "visits": [],
            "token_usage": {},
            "retrieval_trace": {},
            "summary": "",
            "grounding": {},
            "status": "no_findings",
            "trace_id": trace_id or "",
        }
        config = {
            "configurable": {"thread_id": thread_id},
            "recursion_limit": 24,
        }
        # SqliteSaver shares one connection; serialize local invocations.
        with self._lock:
            return self.graph.invoke(initial, config=config)
