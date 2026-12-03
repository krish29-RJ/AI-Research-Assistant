"""Regression tests for exact local Ollama model-tag detection."""

import json
import urllib.request

import pytest

from core.ollama_client import OllamaClient


class FakeResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def read(self):
        return self.payload


@pytest.mark.parametrize(
    ("requested_model", "installed_models", "expected"),
    [
        ("qwen3.5:9b", [{"name": "qwen3.5:9b"}], True),
        ("qwen3.5:9b", [{"name": "qwen3.5:2b"}], False),
        (
            "qwen3.5:9b",
            [{"name": "qwen3.5:9b-instruct-q4_K_M"}],
            False,
        ),
        ("qwen3.5:9b", [{"name": "other/qwen3.5:9b"}], False),
        ("llama3", [{"name": "llama3:latest"}], True),
        ("llama3:latest", [{"name": "llama3"}], True),
    ],
)
def test_check_health_matches_exact_model_reference(
    monkeypatch, requested_model, installed_models, expected
):
    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda *_args, **_kwargs: FakeResponse({"models": installed_models}),
    )
    client = OllamaClient(model=requested_model)

    health = client.check_health()

    assert health["online"] is True
    assert health["model_available"] is expected
    assert client._model_available is expected


def test_check_health_uses_model_field_when_name_is_missing(monkeypatch):
    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda *_args, **_kwargs: FakeResponse(
            {"models": [{"model": "llama3:latest"}]}
        ),
    )
    client = OllamaClient(model="llama3")

    health = client.check_health()

    assert health["model_available"] is True
    assert health["available_models"] == ["llama3:latest"]


def test_check_health_ignores_malformed_model_entries(monkeypatch):
    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda *_args, **_kwargs: FakeResponse(
            {"models": [None, "qwen3.5:9b", {}, {"name": ""}, {"name": "qwen3.5:2b"}]}
        ),
    )
    client = OllamaClient(model="qwen3.5:9b")

    health = client.check_health()

    assert health["online"] is True
    assert health["model_available"] is False
    assert health["available_models"] == ["qwen3.5:2b"]


def test_generate_does_not_use_a_different_installed_model_tag(monkeypatch):
    calls = []

    def fake_urlopen(*_args, **_kwargs):
        calls.append(True)
        return FakeResponse({"models": [{"name": "qwen3.5:2b"}]})

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    client = OllamaClient(model="qwen3.5:9b")

    health = client.check_health()
    response = client.generate("Explain a research citation.")

    assert health["online"] is True
    assert health["model_available"] is False
    assert response == (
        "Local Ollama is unavailable; no model-generated conclusion was produced."
    )
    assert len(calls) == 1



def test_embed_uses_local_ollama_embedding_endpoint(monkeypatch):
    calls = []

    def fake_urlopen(request, timeout):
        calls.append((request, timeout))
        if request.full_url.endswith("/api/tags"):
            return FakeResponse({"models": [{"name": "all-minilm:latest"}]})
        payload = json.loads(request.data.decode("utf-8"))
        assert payload == {
            "model": "all-minilm",
            "input": ["first passage", "second passage"],
            "truncate": True,
            "keep_alive": "30s",
        }
        return FakeResponse({"embeddings": [[0.1, 0.2], [0.3, 0.4]]})

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    client = OllamaClient()

    embeddings = client.embed(["first passage", "second passage"])

    assert embeddings == [[0.1, 0.2], [0.3, 0.4]]
    assert [request.full_url.rsplit("/", 1)[-1] for request, _ in calls] == [
        "tags",
        "embed",
    ]


def test_embed_skips_endpoint_when_embedding_model_is_not_installed(monkeypatch):
    calls = []

    def fake_urlopen(request, timeout):
        calls.append(request.full_url)
        return FakeResponse({"models": [{"name": "qwen3.5:9b"}]})

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    client = OllamaClient()

    assert client.embed(["a local passage"]) is None
    assert calls == ["http://localhost:11434/api/tags"]
    assert client.embed(["another passage"]) is None
    assert len(calls) == 1


def test_embed_rejects_malformed_or_non_finite_vectors(monkeypatch):
    def fake_urlopen(request, timeout):
        if request.full_url.endswith("/api/tags"):
            return FakeResponse({"models": [{"name": "all-minilm"}]})
        return FakeResponse({"embeddings": [[0.1, float("nan")]]})

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    client = OllamaClient()

    assert client.embed(["a local passage"]) is None
    assert client._embedding_model_available is False
