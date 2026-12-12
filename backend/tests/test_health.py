from __future__ import annotations


def test_health_reports_all_components(client):
    client, _app = client
    response = client.get("/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["ready"] is True
    assert payload["status"] == "ok"
    checks = payload["checks"]
    assert checks["database"]["ok"] is True
    assert checks["database"]["backend"] == "sqlite"
    assert checks["vector"]["ok"] is True
    assert checks["vector"]["backend"] == "sqlite"
    assert checks["checkpointer"]["ok"] is True
    assert checks["embedder"]["ok"] is True
    assert checks["reranker"]["ok"] is True
    assert checks["llm"]["fallback"] is True
    assert checks["tracing"]["enabled"] is False
    assert payload["warnings"]


def test_health_returns_503_when_database_is_down(client):
    client, app = client
    runtime = app.state.runtime
    runtime.store.health = lambda: {"ok": False, "error": "simulated failure"}
    response = client.get("/health")
    assert response.status_code == 503
    payload = response.json()
    assert payload["ready"] is False
    assert payload["status"] == "degraded"
    assert payload["checks"]["database"]["ok"] is False


def test_root_metadata(client):
    client, _app = client
    response = client.get("/")
    assert response.status_code == 200
    payload = response.json()
    assert payload["health"] == "/health"
    assert payload["api"] == "/api/v1"
    assert payload["docs"] == "/docs"
