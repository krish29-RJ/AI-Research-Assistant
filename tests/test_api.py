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


def test_plan_endpoint():
    response = client.post("/api/research/plan", json={"query": "Generative AI Agents", "mode": "online"})
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    assert len(data) >= 1
    assert "task_id" in data[0]


def test_android_device_endpoint():
    response = client.get("/api/android/device")
    assert response.status_code == 200
    data = response.json()
    assert "hardware" in data
    assert "flutter_method_channel_example" in data


def test_offline_run_endpoint():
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
