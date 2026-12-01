import sys

import pytest

from research_tools.paths import APP_DIRECTORY_NAME, PROJECT_ROOT, get_data_dir, get_data_path, get_log_dir
from core.runtime.process_manager import backend_environment, reserve_loopback_port, validate_loopback_host


def test_development_uses_existing_project_data_directory(monkeypatch):
    monkeypatch.delenv("AI_RESEARCH_ASSISTANT_DATA_DIR", raising=False)
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert get_data_dir(create=False) == PROJECT_ROOT / "data"


def test_explicit_data_directory_override_wins(monkeypatch, tmp_path):
    target = tmp_path / "app-data"
    monkeypatch.setenv("AI_RESEARCH_ASSISTANT_DATA_DIR", str(target))
    assert get_data_dir() == target.resolve()
    assert target.is_dir()


def test_frozen_macos_uses_user_application_support(monkeypatch, tmp_path):
    monkeypatch.delenv("AI_RESEARCH_ASSISTANT_DATA_DIR", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    assert get_data_dir(create=False) == tmp_path / "Library" / "Application Support" / APP_DIRECTORY_NAME


def test_frozen_windows_uses_local_appdata(monkeypatch, tmp_path):
    monkeypatch.delenv("AI_RESEARCH_ASSISTANT_DATA_DIR", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "LocalAppData"))
    assert get_data_dir(create=False) == tmp_path / "LocalAppData" / APP_DIRECTORY_NAME


def test_frozen_linux_honours_xdg_data_home(monkeypatch, tmp_path):
    monkeypatch.delenv("AI_RESEARCH_ASSISTANT_DATA_DIR", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg-data"))
    assert get_data_dir(create=False) == tmp_path / "xdg-data" / APP_DIRECTORY_NAME


def test_data_and_log_helpers_create_only_expected_directories(monkeypatch, tmp_path):
    monkeypatch.setenv("AI_RESEARCH_ASSISTANT_DATA_DIR", str(tmp_path / "state"))
    report = get_data_path("exports", "report.pdf")
    log_dir = get_log_dir()
    assert report.parent.is_dir()
    assert log_dir.is_dir()


def test_backend_bind_policy_rejects_network_interfaces():
    assert validate_loopback_host("127.0.0.1") == "127.0.0.1"
    assert validate_loopback_host("localhost") == "localhost"
    for host in ("0.0.0.0", "192.168.1.10", "example.com"):
        with pytest.raises(ValueError):
            validate_loopback_host(host)


def test_port_reservation_returns_valid_port():
    port = reserve_loopback_port()
    assert 1 <= port <= 65535


def test_backend_environment_contains_local_only_runtime_settings(tmp_path):
    env = backend_environment(
        45678,
        base_environment={"EXISTING": "value"},
        data_dir=tmp_path / "state",
    )
    assert env["EXISTING"] == "value"
    assert env["AI_RESEARCH_BACKEND_HOST"] == "127.0.0.1"
    assert env["AI_RESEARCH_BACKEND_PORT"] == "45678"
    assert env["AI_RESEARCH_ASSISTANT_DATA_DIR"] == str((tmp_path / "state").resolve())
    assert env["PYTHONUNBUFFERED"] == "1"


@pytest.mark.parametrize("port", (0, -1, 65536, True))
def test_backend_environment_rejects_invalid_ports(port):
    with pytest.raises(ValueError):
        backend_environment(port, base_environment={}, data_dir="/tmp/app-data")


def test_history_database_uses_the_resolved_application_data_directory(monkeypatch, tmp_path):
    from core.research_history import ResearchHistoryStore

    monkeypatch.setenv("AI_RESEARCH_ASSISTANT_DATA_DIR", str(tmp_path / "user-data"))
    monkeypatch.delenv("RESEARCH_HISTORY_DB", raising=False)
    store = ResearchHistoryStore()
    assert store.db_path == (tmp_path / "user-data" / "research_history.sqlite3").resolve()
    assert store.db_path.exists()


def test_research_client_defaults_pdf_downloads_to_local_app_data(monkeypatch, tmp_path):
    from research_tools import ResearchClient

    monkeypatch.setenv("AI_RESEARCH_ASSISTANT_DATA_DIR", str(tmp_path / "user-data"))
    client = ResearchClient(retries=0)
    try:
        assert client.download_dir == (tmp_path / "user-data" / "pdfs").resolve()
        assert client.download_dir.parent.is_dir()
        assert not client.download_dir.exists()  # Created lazily when the first PDF is downloaded.
    finally:
        client.close()


def test_frozen_project_root_uses_pyinstaller_internal_resource_directory(monkeypatch, tmp_path):
    from research_tools.paths import get_project_root

    bundled = tmp_path / "Contents" / "Resources" / "backend" / "_internal"
    bundled.mkdir(parents=True)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(bundled), raising=False)
    assert get_project_root() == bundled.resolve()
