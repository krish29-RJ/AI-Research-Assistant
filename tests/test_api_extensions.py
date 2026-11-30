from fastapi.testclient import TestClient
from api.server import app


client = TestClient(app)


def test_serve_ui_root():
    response = client.get("/")
    assert response.status_code == 200
    assert "AI Research Assistant" in response.text
    assert "text/html" in response.headers["content-type"]


def test_export_markdown():
    payload = {
        "report": {
            "query": "Quantum dots",
            "mode": "online",
            "executive_summary": "Summary of quantum dots.",
            "findings": ["High photoluminescence"],
            "evidence_pool": [
                {
                    "id": "ev_1",
                    "source_title": "Quantum Physics Journal",
                    "source_type": "crossref",
                    "citation": "DOI:10.1000/182",
                    "excerpt": "Colloidal quantum dots exhibit size-dependent bandgaps."
                }
            ],
            "claims": [
                {
                    "claim_id": "c1",
                    "statement": "Quantum dots exhibit tunable optical properties.",
                    "evidence_ids": ["ev_1"],
                    "confidence": 0.95,
                    "verification_status": "verified"
                }
            ],
            "execution_trace": [],
            "total_sources_consulted": 1,
            "total_retries": 0
        },
        "format": "markdown"
    }
    response = client.post("/api/research/export", json=payload)
    assert response.status_code == 200
    assert "# Research Report: Quantum dots" in response.text


def test_export_html():
    payload = {
        "report": {
            "query": "Quantum dots",
            "mode": "online",
            "executive_summary": "Summary of quantum dots.",
            "findings": ["High photoluminescence"],
            "evidence_pool": [],
            "claims": [],
            "execution_trace": [],
            "total_sources_consulted": 0,
            "total_retries": 0
        },
        "format": "html"
    }
    response = client.post("/api/research/export", json=payload)
    assert response.status_code == 200
    assert "<!DOCTYPE html>" in response.text


def test_verify_endpoint():
    payload = {
        "query": "Test query",
        "mode": "online",
        "executive_summary": "Summary",
        "findings": [],
        "evidence_pool": [],
        "claims": [
            {
                "claim_id": "c_unsub",
                "statement": "Unsubstantiated claim",
                "evidence_ids": [],
                "confidence": 0.9,
                "verification_status": "unverified"
            }
        ],
        "execution_trace": [],
        "total_sources_consulted": 0,
        "total_retries": 0
    }
    response = client.post("/api/research/verify", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["claims"][0]["verification_status"] == "insufficient"
