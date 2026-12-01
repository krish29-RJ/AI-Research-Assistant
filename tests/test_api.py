"""
Test suite for FastAPI endpoints serving Pranav's Flutter UI.
"""

from fastapi.testclient import TestClient
from api.server import app

client = TestClient(app)


def test_health_endpoint():
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["owner"] == "Shivansh Goel"
    assert "capabilities" in data


def test_plan_endpoint(monkeypatch):
    # Exercise the local deterministic fallback rather than loading a large model in tests.
    from api import server
    server.agent.llm._is_online = False
    response = client.post("/api/research/plan", json={"query": "Generative AI Agents", "mode": "online"})
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    assert len(data) >= 1
    assert "task_id" in data[0]


def test_offline_run_endpoint(tmp_path, monkeypatch):
    from api import server
    from core.research_history import ResearchHistoryStore

    server.agent.llm._is_online = False
    isolated_history = ResearchHistoryStore(tmp_path / "offline_api_history.sqlite3")
    monkeypatch.setattr(server, "history_store", isolated_history)
    response = client.post("/api/research/run", json={
        "query": "Solar energy conversion",
        "mode": "offline_mac",
        "local_pdf_path": "examples/sample.pdf",
        "auto_extract_top_pdf": False
    })
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "completed"
    assert len(data["findings"]) > 0
    assert len(data["evidence_pool"]) > 0
    assert data["evidence_pool"][0]["page_number"] is not None
    assert data["history_id"]
    assert isolated_history.get(data["history_id"]) is not None


def test_runtime_health_reports_desktop_parent_supervision(monkeypatch):
    from api.server import runtime_health

    monkeypatch.setenv("AI_RESEARCH_DESKTOP_PARENT_PID", "1234")
    assert runtime_health()["parent_process_supervision"] is True
    monkeypatch.setenv("AI_RESEARCH_DESKTOP_PARENT_PID", "invalid")
    assert runtime_health()["parent_process_supervision"] is False
