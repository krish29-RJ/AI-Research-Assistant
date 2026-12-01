from fastapi.testclient import TestClient

from api import server
from core.searxng_runtime.manager import SearXNGError


class FakeSearXNGManager:
    def __init__(self):
        self.install_arguments = []
        self.status_result = {
            "state": "running", "installed": True, "api_online": True,
            "base_url": "http://127.0.0.1:18888", "managed_by_this_app": True,
        }

    def status(self):
        return dict(self.status_result)

    def start_install(self, *, approved):
        self.install_arguments.append(approved)
        return {"action": "started", "installation": {"state": "downloading"}}

    def start(self):
        return {**self.status(), "action": "started_by_this_app"}

    def stop(self):
        return {**self.status(), "action": "stopped_managed_process"}

    def shutdown(self):
        return None


def test_local_searxng_status_route(monkeypatch):
    fake = FakeSearXNGManager()
    monkeypatch.setattr(server, "searxng_runtime", fake)
    response = TestClient(server.app).get("/api/runtime/searxng")
    assert response.status_code == 200
    assert response.json()["base_url"] == "http://127.0.0.1:18888"


def test_local_searxng_install_route_requires_approval(monkeypatch):
    fake = FakeSearXNGManager()
    monkeypatch.setattr(server, "searxng_runtime", fake)
    response = TestClient(server.app).post(
        "/api/runtime/searxng/install", json={"approved": False}
    )
    assert response.status_code == 400
    assert fake.install_arguments == []


def test_local_searxng_install_route_starts_approved_installation(monkeypatch):
    fake = FakeSearXNGManager()
    monkeypatch.setattr(server, "searxng_runtime", fake)
    response = TestClient(server.app).post(
        "/api/runtime/searxng/install", json={"approved": True}
    )
    assert response.status_code == 200
    assert response.json()["action"] == "started"
    assert fake.install_arguments == [True]


def test_local_searxng_start_and_stop_routes(monkeypatch):
    fake = FakeSearXNGManager()
    monkeypatch.setattr(server, "searxng_runtime", fake)
    client = TestClient(server.app)
    started = client.post("/api/runtime/searxng/start")
    stopped = client.post("/api/runtime/searxng/stop")
    assert started.status_code == 200
    assert started.json()["action"] == "started_by_this_app"
    assert stopped.status_code == 200
    assert stopped.json()["action"] == "stopped_managed_process"


def test_local_searxng_start_translates_runtime_errors(monkeypatch):
    class Broken(FakeSearXNGManager):
        def start(self):
            raise SearXNGError("port in use")

    monkeypatch.setattr(server, "searxng_runtime", Broken())
    response = TestClient(server.app).post("/api/runtime/searxng/start")
    assert response.status_code == 503
    assert "port in use" in response.text
