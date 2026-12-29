import importlib

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def hosted(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "1" * 32)
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "test-token")
    monkeypatch.setenv("CLOUDFLARE_MODEL", "@cf/ibm-granite/granite-4.0-h-micro")
    import api.hosted_server as module
    module = importlib.reload(module)
    with TestClient(module.app) as client:
        yield module, client


def test_health_does_not_expose_credentials(hosted):
    module, client = hosted
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert "test-token" not in response.text


def test_status_reports_provider_without_secret(hosted):
    module, client = hosted
    response = client.get("/api/ai/status")
    assert response.status_code == 200
    assert response.json()["configured"] is True
    assert "test-token" not in response.text


def test_generate_forwards_chat_and_returns_text(hosted, monkeypatch):
    module, client = hosted
    class FakeResponse:
        status_code = 200
        def json(self):
            return {"success": True, "result": {"response": "A grounded test response."}}
    captured = {}
    def fake_post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return FakeResponse()
    monkeypatch.setattr(module.requests, "post", fake_post)
    response = client.post("/api/ai/generate", json={"messages": [{"role": "user", "content": "Explain evidence validation."}]})
    assert response.status_code == 200
    assert response.json()["response"] == "A grounded test response."
    assert captured["headers"]["Authorization"] == "Bearer test-token"
    assert captured["json"]["messages"][0]["role"] == "user"


def test_generate_rejects_unknown_origin(hosted):
    module, client = hosted
    response = client.post(
        "/api/ai/generate",
        headers={"Origin": "https://attacker.example"},
        json={"messages": [{"role": "user", "content": "hello"}]},
    )
    assert response.status_code == 403


def test_generate_rejects_blank_or_missing_user_message(hosted):
    module, client = hosted
    response = client.post("/api/ai/generate", json={"messages": [{"role": "assistant", "content": "hello"}]})
    assert response.status_code == 422


def test_generate_requires_server_credentials(hosted, monkeypatch):
    module, client = hosted
    monkeypatch.setattr(module, "API_TOKEN", "")
    response = client.post("/api/ai/generate", json={"messages": [{"role": "user", "content": "hello"}]})
    assert response.status_code == 503
