from pathlib import Path
from subprocess import CompletedProcess

import pytest

from core.ollama_runtime.manager import (
    OFFICIAL_DOWNLOAD_URL,
    OllamaRuntimeError,
    OllamaRuntimeManager,
    _api_url,
    find_ollama_executable,
)


class FakeProcess:
    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs
        self.returncode = None
        self.terminated = False
        self.killed = False

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = 0

    def kill(self):
        self.killed = True
        self.returncode = -9

    def wait(self, timeout=None):
        return self.returncode


@pytest.mark.parametrize(
    "configured,expected",
    [
        ("127.0.0.1:11434", "http://127.0.0.1:11434"),
        ("localhost:11435", "http://localhost:11435"),
        ("http://[::1]:11436", "http://[::1]:11436"),
    ],
)
def test_api_url_accepts_only_loopback_hosts(configured, expected):
    assert _api_url({"OLLAMA_HOST": configured}) == expected


@pytest.mark.parametrize(
    "configured",
    [
        "0.0.0.0:11434",
        "192.168.1.20:11434",
        "https://localhost:11434",
        "https://ollama.com",
        "user:pass@localhost:11434",
        "localhost:99999",
    ],
)
def test_api_url_rejects_non_local_or_invalid_hosts(configured):
    with pytest.raises(OllamaRuntimeError):
        _api_url({"OLLAMA_HOST": configured})


def test_find_ollama_executable_prefers_path_lookup(tmp_path):
    binary = tmp_path / "ollama"
    binary.write_text("test executable")
    found = find_ollama_executable(
        system="linux",
        environ={},
        which=lambda name: str(binary) if name == "ollama" else None,
    )
    assert found == str(binary.resolve())


def test_find_ollama_executable_checks_platform_specific_windows_install_path(tmp_path):
    binary = tmp_path / "Programs" / "Ollama" / "ollama.exe"
    binary.parent.mkdir(parents=True)
    binary.write_text("test executable")
    found = find_ollama_executable(
        system="windows",
        environ={"LOCALAPPDATA": str(tmp_path)},
        which=lambda _: None,
    )
    assert found == str(binary.resolve())


def test_status_reuses_running_service_even_when_cli_is_missing(tmp_path):
    manager = OllamaRuntimeManager(
        environ={},
        system="darwin",
        executable_finder=lambda: None,
        api_probe=lambda _: {"online": True, "version": "0.40.19"},
        data_dir=tmp_path,
    )
    status = manager.status()
    assert status["state"] == "running"
    assert status["installed"] is True
    assert status["api_online"] is True
    assert status["api_version"] == "0.40.19"
    assert status["process_owner"] == "existing_user_service"
    assert status["can_stop"] is False


def test_start_reuses_running_service_and_never_spawns_duplicate(tmp_path):
    spawned = []
    manager = OllamaRuntimeManager(
        environ={},
        system="darwin",
        executable_finder=lambda: "/usr/local/bin/ollama",
        command_runner=lambda *args, **kwargs: CompletedProcess(args[0], 0, "ollama version is 0.40.19", ""),
        process_factory=lambda *args, **kwargs: spawned.append((args, kwargs)),
        api_probe=lambda _: {"online": True, "version": "0.40.19"},
        data_dir=tmp_path,
    )
    result = manager.start()
    assert result["action"] == "reused_existing_service"
    assert spawned == []


def test_missing_ollama_returns_official_download_instruction_without_installing(tmp_path):
    spawned = []
    manager = OllamaRuntimeManager(
        environ={},
        system="windows",
        executable_finder=lambda: None,
        process_factory=lambda *args, **kwargs: spawned.append(args),
        api_probe=lambda _: {"online": False},
        data_dir=tmp_path,
    )
    result = manager.start()
    assert result["state"] == "installation_required"
    assert result["action"] == "installation_required"
    assert result["download_url"] == OFFICIAL_DOWNLOAD_URL
    assert spawned == []


def test_start_launches_only_local_ollama_serve_and_stop_terminates_owned_child(tmp_path):
    process_holder = []
    api_state = {"online": False}
    api_calls = {"count": 0}

    def api_probe(_):
        api_calls["count"] += 1
        if api_calls["count"] >= 2:
            api_state["online"] = True
        return {**api_state, "version": "test-version" if api_state["online"] else None}

    def fake_process_factory(args, **kwargs):
        process = FakeProcess(args, **kwargs)
        process_holder.append(process)
        return process

    def fake_runner(args, **kwargs):
        return CompletedProcess(args, 0, "ollama version is test-version", "")

    manager = OllamaRuntimeManager(
        environ={"PATH": "/usr/bin", "OLLAMA_MODELS": str(tmp_path / "models")},
        system="linux",
        executable_finder=lambda: "/usr/bin/ollama",
        command_runner=fake_runner,
        process_factory=fake_process_factory,
        api_probe=api_probe,
        data_dir=tmp_path / "app-data",
        startup_timeout=1,
        poll_interval=0,
        sleeper=lambda _: None,
    )

    started = manager.start()
    assert started["action"] == "started_by_this_app"
    assert started["managed_by_this_app"] is True
    process = process_holder[0]
    assert process.args == (["/usr/bin/ollama", "serve"],)
    assert process.kwargs["env"]["OLLAMA_HOST"] == "127.0.0.1:11434"
    assert process.kwargs["env"]["OLLAMA_MODELS"] == str(tmp_path / "models")
    assert Path(process.kwargs["stdout"].name).name == "ollama.log"

    stopped = manager.stop()
    assert stopped["action"] == "stopped_app_owned_service"
    assert process.terminated is True
    assert manager.status()["managed_by_this_app"] is False


def test_stop_does_not_stop_an_independently_running_service(tmp_path):
    manager = OllamaRuntimeManager(
        environ={},
        system="linux",
        executable_finder=lambda: "/usr/bin/ollama",
        api_probe=lambda _: {"online": True, "version": "0.40.19"},
        data_dir=tmp_path,
    )
    result = manager.stop()
    assert result["action"] == "left_existing_service_running"
    assert result["api_online"] is True


def test_shutdown_only_terminates_child_owned_by_manager(tmp_path):
    process_holder = []
    def factory(args, **kwargs):
        process = FakeProcess(args, **kwargs)
        process_holder.append(process)
        return process

    api_state = {"online": False}
    api_calls = {"count": 0}
    def api_probe(_):
        api_calls["count"] += 1
        if api_calls["count"] >= 2:
            api_state["online"] = True
        return {**api_state, "version": "x" if api_state["online"] else None}
    manager = OllamaRuntimeManager(
        environ={}, system="linux", executable_finder=lambda: "/usr/bin/ollama",
        command_runner=lambda args, **kwargs: CompletedProcess(args, 0, "version", ""),
        process_factory=factory,
        api_probe=api_probe, data_dir=tmp_path,
        startup_timeout=1, poll_interval=0, sleeper=lambda _: None,
    )
    manager.start()
    manager.shutdown()
    assert process_holder[0].terminated is True
    assert manager.status()["managed_by_this_app"] is False


def test_api_url_uses_existing_base_url_when_ollama_host_is_not_set():
    assert _api_url({"OLLAMA_BASE_URL": "http://localhost:11434"}) == "http://localhost:11434"


def test_runtime_api_endpoints_use_manager_without_installing_or_downloading(monkeypatch):
    from fastapi.testclient import TestClient
    from api import server

    class FakeManager:
        def status(self):
            return {"state": "running", "api_online": True, "process_owner": "existing_user_service"}

        def start(self):
            return {"action": "reused_existing_service", "api_online": True}

        def stop(self):
            return {"action": "left_existing_service_running", "api_online": True}

        def shutdown(self):
            return None

    monkeypatch.setattr(server, "ollama_runtime", FakeManager())
    with TestClient(server.app) as client:
        status = client.get("/api/runtime/ollama")
        started = client.post("/api/runtime/ollama/start")
        stopped = client.post("/api/runtime/ollama/stop")

    assert status.status_code == 200
    assert status.json()["process_owner"] == "existing_user_service"
    assert started.status_code == 200
    assert started.json()["action"] == "reused_existing_service"
    assert stopped.status_code == 200
    assert stopped.json()["action"] == "left_existing_service_running"
