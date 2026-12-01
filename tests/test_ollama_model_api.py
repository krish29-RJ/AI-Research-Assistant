from fastapi.testclient import TestClient

from api import server


class FakeModelManager:
    def __init__(self):
        self.start_arguments = []
        self.job = {"job_id": "job123", "model": "qwen3.5:2b", "state": "downloading"}

    def catalogue(self):
        return {"models": [{"tag": "qwen3.5:2b", "installed": False}], "free_disk_gb": 100}

    def start_pull(self, model, *, approved):
        self.start_arguments.append((model, approved))
        if model == "installed:model":
            return {"action": "already_installed", "installed": True}
        return {"action": "started", "job": dict(self.job)}

    def current_job(self):
        return None

    def job_status(self, job_id):
        if job_id != self.job["job_id"]:
            from core.ollama_runtime.model_manager import ModelDownloadError
            raise ModelDownloadError("Model download job was not found.")
        return dict(self.job)

    def cancel(self, job_id):
        self.job["state"] = "cancelled"
        return dict(self.job)

    def shutdown(self):
        return None


def test_model_catalogue_api(monkeypatch):
    fake = FakeModelManager()
    monkeypatch.setattr(server, "ollama_model_manager", fake)
    response = TestClient(server.app).get("/api/runtime/models")
    assert response.status_code == 200
    assert response.json()["models"][0]["tag"] == "qwen3.5:2b"


def test_pull_api_requires_approval_before_calling_manager(monkeypatch):
    fake = FakeModelManager()
    monkeypatch.setattr(server, "ollama_model_manager", fake)
    response = TestClient(server.app).post(
        "/api/runtime/models/pull",
        json={"model": "qwen3.5:2b", "approved": False},
    )
    assert response.status_code == 400
    assert fake.start_arguments == []


def test_pull_api_starts_approved_local_download(monkeypatch):
    fake = FakeModelManager()
    monkeypatch.setattr(server, "ollama_model_manager", fake)
    response = TestClient(server.app).post(
        "/api/runtime/models/pull",
        json={"model": "qwen3.5:2b", "approved": True},
    )
    assert response.status_code == 200
    assert response.json()["action"] == "started"
    assert fake.start_arguments == [("qwen3.5:2b", True)]


def test_pull_status_and_cancel_routes(monkeypatch):
    fake = FakeModelManager()
    monkeypatch.setattr(server, "ollama_model_manager", fake)
    client = TestClient(server.app)
    status = client.get("/api/runtime/models/pull/job123")
    cancelled = client.post("/api/runtime/models/pull/job123/cancel")
    assert status.status_code == 200
    assert status.json()["state"] == "downloading"
    assert cancelled.status_code == 200
    assert cancelled.json()["state"] == "cancelled"


def test_pull_status_returns_404_for_unknown_job(monkeypatch):
    fake = FakeModelManager()
    monkeypatch.setattr(server, "ollama_model_manager", fake)
    response = TestClient(server.app).get("/api/runtime/models/pull/unknown")
    assert response.status_code == 404


def test_current_pull_endpoint_returns_none_when_no_download_exists(monkeypatch):
    fake = FakeModelManager()
    monkeypatch.setattr(server, "ollama_model_manager", fake)
    response = TestClient(server.app).get("/api/runtime/models/pull/current")
    assert response.status_code == 200
    assert response.json() is None
