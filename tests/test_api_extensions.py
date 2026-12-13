from concurrent.futures import ThreadPoolExecutor
import threading
import os
import time

from fastapi.testclient import TestClient
from api.server import app
from core.research_history import ResearchHistoryStore
from core.schemas import ResearchMode, ResearchReport


client = TestClient(app)


def test_root_identifies_the_local_web_helper():
    response = client.get("/")
    assert response.status_code == 200
    assert "AI Research Assistant" in response.text
    assert "local research helper is running" in response.text
    assert "Return to the AI Research Assistant website" in response.text
    assert "href='/dev'" in response.text
    assert "text/html" in response.headers["content-type"]


def test_original_browser_ui_is_available_on_the_local_dev_route():
    response = client.get("/dev")
    assert response.status_code == 200
    assert "AI Research Assistant" in response.text
    assert 'id="pdfLibraryList"' in response.text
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


def test_upload_pdf_returns_backend_contract_and_uses_safe_storage_name(monkeypatch):
    from pathlib import Path

    sample = Path("examples/sample.pdf").read_bytes()
    response = client.post(
        "/api/research/upload-pdf",
        files={"file": ("../../unsafe-name.pdf", sample, "application/pdf")},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["original_filename"] == "unsafe-name.pdf"
    assert data["details"]["page_count"] >= 1
    assert data["details"]["chunks_indexed"] >= 1
    saved = Path(data["file_path"]).resolve()
    expected_upload_dir = Path(os.getenv("AI_RESEARCH_ASSISTANT_DATA_DIR", "data")) / "uploads"
    assert saved.parent == expected_upload_dir.resolve()
    assert saved.exists()
    saved.unlink(missing_ok=True)
    from api import server
    (server.UPLOAD_METADATA_DIR / f"{saved.stem}.json").unlink(missing_ok=True)


def test_upload_pdf_rejects_non_pdf_content():
    response = client.post(
        "/api/research/upload-pdf",
        files={"file": ("not-a-pdf.pdf", b"not a pdf", "application/pdf")},
    )
    assert response.status_code == 400


def test_upload_pdf_enforces_size_limit(monkeypatch):
    monkeypatch.setenv("MAX_PDF_UPLOAD_BYTES", "4")
    response = client.post(
        "/api/research/upload-pdf",
        files={"file": ("large.pdf", b"%PDF-12345", "application/pdf")},
    )
    assert response.status_code == 413


def test_offline_plan_requires_uploaded_or_example_pdf():
    response = client.post(
        "/api/research/plan",
        json={"query": "solar energy", "mode": "offline_mac"},
    )
    assert response.status_code == 400



def _history_report(query="API history test"):
    return ResearchReport(
        query=query,
        mode=ResearchMode.ONLINE,
        executive_summary="History API test summary",
        findings=["A test finding."],
        evidence_pool=[],
        claims=[],
        execution_trace=[],
        total_sources_consulted=0,
        total_retries=0,
    )


def test_history_list_open_delete_endpoints(tmp_path, monkeypatch):
    from api import server

    store = ResearchHistoryStore(tmp_path / "api_history.sqlite3")
    monkeypatch.setattr(server, "history_store", store)
    report = _history_report()
    report_id = store.save(report)

    listed = client.get("/api/research/history")
    assert listed.status_code == 200
    assert any(item["id"] == report_id for item in listed.json())

    opened = client.get(f"/api/research/history/{report_id}")
    assert opened.status_code == 200
    assert opened.json()["query"] == "API history test"
    assert opened.json()["history_id"] == report_id

    deleted = client.delete(f"/api/research/history/{report_id}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
    assert client.get(f"/api/research/history/{report_id}").status_code == 404


def test_completed_research_is_saved_automatically(tmp_path, monkeypatch):
    from api import server

    store = ResearchHistoryStore(tmp_path / "auto_history.sqlite3")
    monkeypatch.setattr(server, "history_store", store)
    monkeypatch.setattr(server.agent, "run", lambda **kwargs: _history_report(kwargs["query"]))

    response = client.post("/api/research/run", json={
        "query": "Automatically saved report",
        "mode": "online",
        "auto_extract_top_pdf": False,
    })
    assert response.status_code == 200
    report_id = response.json()["history_id"]
    assert report_id
    assert store.get(report_id).query == "Automatically saved report"


def test_cors_preflight_allows_history_delete():
    response = client.options(
        "/api/research/history/test-report",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "DELETE",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert "DELETE" in response.headers["access-control-allow-methods"]


def test_concurrent_research_requests_are_serialized(tmp_path, monkeypatch):
    from api import server

    store = ResearchHistoryStore(tmp_path / "concurrent_history.sqlite3")
    monkeypatch.setattr(server, "history_store", store)

    state_lock = threading.Lock()
    state = {"active": 0, "maximum_active": 0}

    def fake_run(**kwargs):
        with state_lock:
            state["active"] += 1
            state["maximum_active"] = max(state["maximum_active"], state["active"])
        time.sleep(0.05)
        with state_lock:
            state["active"] -= 1
        return _history_report(kwargs["query"])

    monkeypatch.setattr(server.agent, "run", fake_run)

    def submit(query):
        with TestClient(server.app) as request_client:
            return request_client.post("/api/research/run", json={
                "query": query,
                "mode": "online",
                "auto_extract_top_pdf": False,
            })

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(submit, ["Concurrent run A", "Concurrent run B"]))

    assert [response.status_code for response in responses] == [200, 200]
    assert state["maximum_active"] == 1
    assert len(store.list_reports()) == 2


def test_pdf_upload_indexing_is_serialized_with_research_run(tmp_path, monkeypatch, sample_pdf):
    from pathlib import Path
    from api import server

    store = ResearchHistoryStore(tmp_path / "upload_lock_history.sqlite3")
    monkeypatch.setattr(server, "history_store", store)

    state_lock = threading.Lock()
    state = {"active": 0, "maximum_active": 0}

    def observe_shared_agent_access():
        with state_lock:
            state["active"] += 1
            state["maximum_active"] = max(state["maximum_active"], state["active"])
        time.sleep(0.05)
        with state_lock:
            state["active"] -= 1

    monkeypatch.setattr(
        server.agent,
        "run",
        lambda **kwargs: (observe_shared_agent_access() or _history_report(kwargs["query"])),
    )
    monkeypatch.setattr(
        server.agent.offline_analyzer,
        "index_pdf",
        lambda _path: (observe_shared_agent_access() or {
            "success": True, "page_count": 1, "chunks_indexed": 1,
        }),
    )

    def submit_run():
        with TestClient(server.app) as request_client:
            return request_client.post("/api/research/run", json={
                "query": "Research with upload isolation",
                "mode": "online",
                "auto_extract_top_pdf": False,
            })

    def submit_upload():
        with TestClient(server.app) as request_client:
            return request_client.post(
                "/api/research/upload-pdf",
                files={"file": ("locking-test.pdf", sample_pdf.read_bytes(), "application/pdf")},
            )

    with ThreadPoolExecutor(max_workers=2) as executor:
        run_future = executor.submit(submit_run)
        upload_future = executor.submit(submit_upload)
        run_response = run_future.result()
        upload_response = upload_future.result()

    assert run_response.status_code == 200
    assert upload_response.status_code == 200
    assert state["maximum_active"] == 1
    uploaded_path = Path(upload_response.json()["file_path"])
    uploaded_path.unlink(missing_ok=True)
    (server.UPLOAD_METADATA_DIR / f"{uploaded_path.stem}.json").unlink(missing_ok=True)
