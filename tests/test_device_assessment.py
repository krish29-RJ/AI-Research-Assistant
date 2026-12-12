from core.device_assessment.compatibility import GB, assess_compatibility, profile_for_memory
from core.device_assessment.model_catalog import recommend_models
from core.device_assessment.models import HardwareSnapshot


def _snapshot(total_gb=16, available_gb=10, os_name="macOS", architecture="arm64"):
    return HardwareSnapshot(
        os_name=os_name,
        architecture=architecture,
        total_memory_bytes=total_gb * GB,
        available_memory_bytes=available_gb * GB,
        free_disk_bytes=100 * GB,
    )


def test_profiles_use_non_overlapping_memory_boundaries():
    assert profile_for_memory(4 * GB)[0] == "ultra_low"
    assert profile_for_memory(8 * GB)[0] == "entry"
    assert profile_for_memory(16 * GB)[0] == "standard"
    assert profile_for_memory(32 * GB)[0] == "high_performance"
    assert profile_for_memory(4 * GB - 1)[0] == "below_minimum"


def test_compatibility_requires_supported_os_and_64_bit_architecture():
    assert assess_compatibility(_snapshot())["status"] == "supported"
    unsupported_os = assess_compatibility(_snapshot(os_name="FreeBSD"))
    assert unsupported_os["status"] == "unsupported"
    unsupported_arch = assess_compatibility(_snapshot(architecture="i386"))
    assert unsupported_arch["status"] == "unsupported"


def test_recommendations_consider_available_memory_not_only_total_memory():
    very_low_available = recommend_models("standard", 1 * GB, free_disk_bytes=100 * GB)
    assert very_low_available == []

    low_available = recommend_models("standard", 3 * GB, free_disk_bytes=100 * GB)
    assert [item.ollama_tag for item in low_available] == ["qwen3.5:0.8b"]

    enough_available = recommend_models("standard", 8 * GB, free_disk_bytes=100 * GB)
    assert [item.ollama_tag for item in enough_available] == [
        "qwen3.5:0.8b", "qwen3.5:2b", "qwen3.5:4b"
    ]
    assert enough_available[-1].recommendation == "recommended"
    assert all(item.benchmark_required for item in enough_available)


def test_unsupported_platform_has_no_model_recommendations():
    assert recommend_models("high_performance", 64 * GB, supported_platform=False, free_disk_bytes=100 * GB) == []


def test_assessment_route_returns_collected_local_result(monkeypatch):
    from fastapi.testclient import TestClient
    from api import server

    expected = {
        "hardware": {"os_name": "macOS", "total_memory_bytes": 16 * GB},
        "compatibility": {"status": "supported", "profile": "standard"},
        "ollama": {"online": False, "installed_models": [], "loaded_models": []},
        "model_recommendations": [],
        "privacy": {"network": "localhost only"},
    }
    monkeypatch.setattr(server, "collect_device_assessment", lambda: expected)
    applied_policy = {
        "ollama_context_tokens": 2048,
        "max_parallel_local_jobs": 1,
        "suggested_searxng_threads": 1,
        "max_parallel_page_fetches": 1,
    }
    monkeypatch.setattr(server, "_effective_runtime_policy", applied_policy)
    expected["compatibility"]["suggested_runtime_policy"] = applied_policy
    response = TestClient(server.app).get("/api/device-assessment")
    assert response.status_code == 200
    assert response.json() == expected


def test_api_startup_applies_hardware_limits_to_both_ollama_clients_and_search(monkeypatch):
    from api import server

    monkeypatch.setattr(server, "_effective_runtime_policy", None)
    expected_policy = {
        "ollama_context_tokens": 4096,
        "max_parallel_local_jobs": 1,
        "suggested_searxng_threads": 2,
        "max_parallel_page_fetches": 1,
    }

    def fake_apply_runtime_policy(**kwargs):
        for client in kwargs["ollama_clients"]:
            client.num_ctx = expected_policy["ollama_context_tokens"]
        kwargs["searxng_runtime"].configure_worker_threads(
            expected_policy["suggested_searxng_threads"]
        )
        return {
            "compatibility": {"profile": "standard"},
            "policy": expected_policy,
        }

    monkeypatch.setattr(server, "apply_runtime_policy", fake_apply_runtime_policy)
    applied = server._apply_startup_runtime_policy()

    assert applied == expected_policy
    assert server.ollama.num_ctx == 4096
    assert server.agent.llm.num_ctx == 4096
    assert server.searxng_runtime.worker_threads == 2


def test_benchmark_endpoint_refuses_to_download_uninstalled_model(monkeypatch):
    from fastapi.testclient import TestClient
    from api import server

    def reject(model, num_predict):
        raise ModelNotInstalledError("That model is not installed.")

    from core.device_assessment.benchmark import ModelNotInstalledError
    monkeypatch.setattr(server, "benchmark_local_model", reject)
    response = TestClient(server.app).post(
        "/api/device-assessment/benchmark",
        json={"model": "qwen3.5:4b", "num_predict": 32},
    )
    assert response.status_code == 404
    assert "never downloads" not in response.text  # Error stays short and explicit.


def test_benchmark_request_bounds_generation_size():
    from fastapi.testclient import TestClient
    from api import server

    response = TestClient(server.app).post(
        "/api/device-assessment/benchmark",
        json={"model": "qwen3.5:4b", "num_predict": 500},
    )
    assert response.status_code == 422


def test_runtime_policy_scales_down_for_low_memory_devices():
    ultra = assess_compatibility(_snapshot(total_gb=6, available_gb=3))["suggested_runtime_policy"]
    standard = assess_compatibility(_snapshot(total_gb=16, available_gb=8))["suggested_runtime_policy"]
    constrained_standard = assess_compatibility(
        _snapshot(total_gb=16, available_gb=6)
    )["suggested_runtime_policy"]

    assert ultra["ollama_context_tokens"] < standard["ollama_context_tokens"]
    assert ultra["suggested_searxng_threads"] < standard["suggested_searxng_threads"]
    assert constrained_standard["ollama_context_tokens"] == 4096
    assert constrained_standard["suggested_searxng_threads"] == 2
    assert standard["max_parallel_local_jobs"] == 1
    assert standard["max_parallel_page_fetches"] == 1


def test_runtime_policy_uses_safe_limits_when_available_memory_is_unknown():
    policy = assess_compatibility(
        _snapshot(total_gb=32, available_gb=0)
    )["suggested_runtime_policy"]

    assert policy["ollama_context_tokens"] == 2048
    assert policy["suggested_searxng_threads"] == 1
    assert policy["max_parallel_local_jobs"] == 1
    assert policy["max_parallel_page_fetches"] == 1


def test_apply_runtime_policy_configures_ollama_and_managed_search():
    from core.device_assessment.service import apply_runtime_policy

    class FakeOllama:
        num_ctx = None

    class FakeSearXNG:
        worker_threads = None

        def configure_worker_threads(self, count):
            self.worker_threads = count

    ollama = FakeOllama()
    searxng = FakeSearXNG()
    result = apply_runtime_policy(
        snapshot=_snapshot(total_gb=16, available_gb=6),
        ollama_clients=(ollama,),
        searxng_runtime=searxng,
    )

    assert result["policy"]["ollama_context_tokens"] == 4096
    assert ollama.num_ctx == 4096
    assert searxng.worker_threads == 2


def test_ollama_probe_refuses_non_local_hosts(monkeypatch):
    from core.device_assessment.ollama_probe import probe_ollama

    monkeypatch.setenv("OLLAMA_BASE_URL", "https://example.com:11434")
    result = probe_ollama()
    assert result["online"] is False
    assert "localhost" in result["error"]


def test_benchmark_uses_only_an_installed_model_and_reports_speed(monkeypatch):
    from core.device_assessment import benchmark

    calls = []

    def fake_request(path, method="GET", payload=None, timeout=1.5):
        calls.append((path, method, payload))
        if path == "/api/tags":
            return {"models": [{"name": "qwen3.5:0.8b"}]}
        return {
            "response": "BENCHMARK_OK",
            "prompt_eval_count": 12,
            "eval_count": 32,
            "eval_duration": 2_000_000_000,
            "load_duration": 500_000_000,
        }

    monkeypatch.setattr(benchmark, "_request_json", fake_request)
    result = benchmark.benchmark_local_model("qwen3.5:0.8b", num_predict=32)
    assert result["tokens_per_second"] == 16.0
    assert [call[0] for call in calls] == ["/api/tags", "/api/generate"]
    assert calls[1][2]["stream"] is False
    assert calls[1][2]["think"] is False


def test_model_recommendations_require_download_and_temporary_disk_space():
    assert recommend_models("entry", 8 * GB, free_disk_bytes=2 * GB) == []
    models = recommend_models("entry", 8 * GB, free_disk_bytes=6 * GB)
    assert [item.ollama_tag for item in models] == ["qwen3.5:0.8b", "qwen3.5:2b"]
    assert models[-1].minimum_free_disk_gb == 6.0


def test_installed_recommended_model_is_marked_as_not_needing_download(monkeypatch):
    from core.device_assessment import service

    monkeypatch.setattr(service, "collect_hardware_snapshot", lambda: _snapshot(total_gb=16, available_gb=8))
    monkeypatch.setattr(service, "probe_ollama", lambda: {
        "online": True,
        "installed_models": [{"name": "qwen3.5:4b"}],
        "loaded_models": [],
    })
    result = service.collect_device_assessment()
    matching = next(item for item in result["model_recommendations"] if item["ollama_tag"] == "qwen3.5:4b")
    assert matching["already_installed"] is True
    assert matching["download_required"] is False
    assert matching["recommendation"] == "already_installed"


def test_benchmark_refuses_a_model_missing_from_local_ollama(monkeypatch):
    from core.device_assessment import benchmark

    monkeypatch.setattr(benchmark, "_request_json", lambda *args, **kwargs: {"models": []})
    import pytest
    with pytest.raises(benchmark.ModelNotInstalledError):
        benchmark.benchmark_local_model("qwen3.5:4b", num_predict=16)


def test_runtime_liveness_endpoint_is_independent_of_ollama():
    from fastapi.testclient import TestClient
    from api.server import app

    response = TestClient(app).get("/api/runtime/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "service": "local-backend",
        "parent_process_supervision": False,
    }


def test_benchmark_disables_thinking_and_requires_response_text(monkeypatch):
    from core.device_assessment import benchmark

    calls = []

    def fake_request(path, method="GET", payload=None, timeout=1.5):
        calls.append((path, method, payload))
        if path == "/api/tags":
            return {"models": [{"name": "qwen3.5:9b"}]}
        return {
            "response": "BENCHMARK_OK",
            "prompt_eval_count": 8,
            "eval_count": 3,
            "eval_duration": 1_000_000_000,
            "load_duration": 100_000_000,
        }

    monkeypatch.setattr(benchmark, "_request_json", fake_request)
    result = benchmark.benchmark_local_model("qwen3.5:9b", num_predict=32)
    assert result["generated_tokens"] == 3
    assert calls[1][2]["think"] is False
    assert calls[1][2]["prompt"] == "Reply with exactly: BENCHMARK_OK"


def test_benchmark_rejects_empty_model_response(monkeypatch):
    import pytest
    from core.device_assessment import benchmark
    from core.device_assessment.ollama_probe import OllamaProbeError

    def fake_request(path, method="GET", payload=None, timeout=1.5):
        if path == "/api/tags":
            return {"models": [{"name": "qwen3.5:9b"}]}
        return {
            "response": "",
            "thinking": "The model used its token budget thinking.",
            "eval_count": 32,
            "eval_duration": 1_000_000_000,
        }

    monkeypatch.setattr(benchmark, "_request_json", fake_request)
    with pytest.raises(OllamaProbeError, match="without returning response text"):
        benchmark.benchmark_local_model("qwen3.5:9b", num_predict=32)
