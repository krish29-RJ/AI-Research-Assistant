import io
import json
import os
import socket
import ssl
import subprocess
import tarfile
import threading
from pathlib import Path

import pytest

from core.searxng_runtime.manager import (
    DEFAULT_PORT,
    SearXNGError,
    SearXNGRuntimeManager,
    _loopback_url,
)


def _free_loopback_port():
    with socket.socket() as candidate:
        candidate.bind(("127.0.0.1", 0))
        return candidate.getsockname()[1]


class FakeResponse:
    def __init__(self, body=b"", headers=None, status=200):
        self.body = body
        self.headers = headers or {"Content-Type": "text/html; charset=utf-8"}
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def read(self, size=-1):
        return self.body if size < 0 else self.body[:size]


class FakeProcess:
    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs
        self.returncode = None
        self.terminated = False

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = 0

    def wait(self, timeout=None):
        return self.returncode

    def kill(self):
        self.returncode = -9


def test_loopback_url_accepts_only_local_plain_http_addresses():
    assert _loopback_url("127.0.0.1:18888") == "http://127.0.0.1:18888"
    assert _loopback_url("http://localhost") == "http://localhost:18888"
    for value in (
        "https://127.0.0.1:18888",
        "http://example.com:18888",
        "http://192.168.1.4:18888",
        "http://127.0.0.1:18888/search",
        "http://user:pass@127.0.0.1:18888",
    ):
        with pytest.raises(SearXNGError):
            _loopback_url(value)


def test_default_https_opener_uses_certifi_with_certificate_verification(monkeypatch, tmp_path):
    import core.searxng_runtime.manager as manager_module

    captured = {}

    def fake_urlopen(request, *, timeout, context):
        captured.update(request=request, timeout=timeout, context=context)
        return FakeResponse(b"secure response")

    monkeypatch.setattr(manager_module, "urlopen", fake_urlopen)
    manager = SearXNGRuntimeManager(root_dir=tmp_path / "component")
    request = manager_module.Request("https://github.com/example/archive.tar.gz")
    with manager._open_request(request, timeout=12) as response:
        assert response.read() == b"secure response"

    context = captured["context"]
    assert captured["request"] is request
    assert captured["timeout"] == 12
    assert isinstance(context, ssl.SSLContext)
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True
    assert manager._certificate_bundle.endswith("cacert.pem")


def test_configured_certificate_bundle_is_respected_and_passed_to_child_environment(tmp_path):
    import certifi

    custom_bundle = tmp_path / "custom-ca.pem"
    custom_bundle.write_bytes(Path(certifi.where()).read_bytes())
    manager = SearXNGRuntimeManager(
        root_dir=tmp_path / "component",
        environ={"SSL_CERT_FILE": str(custom_bundle)},
    )
    environment = manager._trusted_network_environment()
    assert manager._certificate_bundle == str(custom_bundle)
    assert environment["SSL_CERT_FILE"] == str(custom_bundle)
    assert environment["REQUESTS_CA_BUNDLE"] == str(custom_bundle)
    assert environment["PIP_CERT"] == str(custom_bundle)


def test_status_reports_installation_required_without_touching_system(tmp_path):
    port = _free_loopback_port()
    manager = SearXNGRuntimeManager(
        root_dir=tmp_path / "component", base_url=f"127.0.0.1:{port}"
    )
    status = manager.status()
    assert status["state"] == "installation_required"
    assert status["installed"] is False
    assert status["api_online"] is False
    assert status["process_owner"] == "not_running"


def test_settings_are_private_loopback_only_and_enable_json(tmp_path):
    path = SearXNGRuntimeManager.write_settings(tmp_path / "settings.yml", port=19991)
    settings = path.read_text(encoding="utf-8")
    assert 'bind_address: "127.0.0.1"' in settings
    assert "port: 19991" in settings
    assert "- json" in settings
    assert "public_instance: false" in settings
    assert "limiter: false" in settings
    assert "url: false" in settings
    secret = settings.split('secret_key: "', 1)[1].split('"', 1)[0]
    assert len(secret) == 64
    assert path.stat().st_size < 4096


def test_installed_local_searxng_is_reused_not_spawned(tmp_path):
    calls = []
    manager = SearXNGRuntimeManager(
        root_dir=tmp_path,
        base_url="127.0.0.1:18888",
        opener=lambda request, timeout=1.5: FakeResponse(
            b"<html><title>SearXNG</title></html>"
        ),
        process_factory=lambda *a, **kw: calls.append((a, kw)),
    )
    manager.configure_worker_threads(4)
    result = manager.start()
    assert result["action"] == "reused_existing_service"
    assert manager.worker_threads == 4
    assert calls == []
    assert result["process_owner"] == "existing_user_service"


def test_searxng_worker_thread_configuration_is_bounded(tmp_path):
    manager = SearXNGRuntimeManager(root_dir=tmp_path)
    assert manager.worker_threads == 2

    for invalid in (0, 7, True, 2.5):
        with pytest.raises(ValueError, match="between 1 and 6"):
            manager.configure_worker_threads(invalid)

    assert manager.worker_threads == 2


def test_start_refuses_to_take_over_a_non_searxng_local_port(tmp_path, monkeypatch):
    source = tmp_path / "source"
    (source / "searx").mkdir(parents=True)
    (source / "searx" / "webapp.py").write_text("", encoding="utf-8")
    python = tmp_path / "python"
    python.write_text("", encoding="utf-8")
    config = tmp_path / "config"
    SearXNGRuntimeManager.write_settings(config / "settings.yml")
    port = _free_loopback_port()
    manager = SearXNGRuntimeManager(
        root_dir=tmp_path,
        source_dir=source,
        python_executable=python,
        config_dir=config,
        base_url=f"127.0.0.1:{port}",
        opener=lambda request, timeout=1.5: FakeResponse(b"<html>ordinary local page</html>"),
        command_runner=lambda *a, **kw: type("Result", (), {"returncode": 0, "stdout": "3.13\nTrue\nTrue\n"})(),
    )
    with socket.socket() as occupied:
        occupied.bind(("127.0.0.1", port))
        occupied.listen(1)
        with pytest.raises(SearXNGError, match="already in use"):
            manager.start()


def test_stop_only_terminates_the_child_owned_by_this_manager(tmp_path):
    source = tmp_path / "source"
    (source / "searx").mkdir(parents=True)
    (source / "searx" / "webapp.py").write_text("", encoding="utf-8")
    python = tmp_path / "python"
    python.write_text("", encoding="utf-8")
    process = FakeProcess()
    probes = iter([
        FakeResponse(b"<html>ordinary local page</html>"),
        FakeResponse(b"<html>ordinary local page</html>"),
    ])
    manager = SearXNGRuntimeManager(
        root_dir=tmp_path,
        source_dir=source,
        python_executable=python,
        base_url="127.0.0.1:18889",
        opener=lambda request, timeout=1.5: next(probes),
        process_factory=lambda *a, **kw: process,
        command_runner=lambda *a, **kw: type("Result", (), {"returncode": 0, "stdout": "3.13\nTrue\nTrue\n"})(),
        startup_timeout=0.01,
        poll_interval=0,
        sleeper=lambda _: None,
    )
    manager._process = process
    manager.stop()
    assert process.terminated is True


def test_install_requires_approval_and_only_creates_local_job(tmp_path):
    manager = SearXNGRuntimeManager(root_dir=tmp_path / "components")
    with pytest.raises(SearXNGError, match="approval"):
        manager.start_install(approved=False)
    assert manager._install_job is None


def test_install_requires_supported_os(tmp_path):
    manager = SearXNGRuntimeManager(root_dir=tmp_path, system="freebsd")
    with pytest.raises(SearXNGError, match="operating system"):
        manager.start_install(approved=True)


def test_archive_extraction_rejects_path_traversal(tmp_path):
    archive_path = tmp_path / "unsafe.tar"
    with tarfile.open(archive_path, "w") as archive:
        info = tarfile.TarInfo("../../escape.txt")
        payload = b"unsafe"
        info.size = len(payload)
        archive.addfile(info, io.BytesIO(payload))
    with tarfile.open(archive_path, "r") as archive:
        with pytest.raises(SearXNGError, match="unsafe path"):
            SearXNGRuntimeManager._safe_extract(archive, tmp_path / "extract")
    assert not (tmp_path.parent / "escape.txt").exists()


def test_archive_extraction_materializes_internal_directory_links_and_rejects_escaping_links(tmp_path):
    safe_archive = tmp_path / "safe-link.tar"
    with tarfile.open(safe_archive, "w") as archive:
        directory = tarfile.TarInfo("source/httpd")
        directory.type = tarfile.DIRTYPE
        archive.addfile(directory)
        payload = b"target file"
        info = tarfile.TarInfo("source/httpd/site.conf")
        info.size = len(payload)
        archive.addfile(info, io.BytesIO(payload))
        link = tarfile.TarInfo("source/apache2")
        link.type = tarfile.SYMTYPE
        link.linkname = "httpd"
        archive.addfile(link)
    safe_destination = tmp_path / "safe-extract"
    with tarfile.open(safe_archive, "r") as archive:
        SearXNGRuntimeManager._safe_extract(archive, safe_destination)
    materialized_link = safe_destination / "source" / "apache2"
    assert materialized_link.is_dir()
    assert not materialized_link.is_symlink()
    assert (materialized_link / "site.conf").read_text() == "target file"

    chain_archive = tmp_path / "chain-link.tar"
    with tarfile.open(chain_archive, "w") as archive:
        payload = b"python runtime binary"
        info = tarfile.TarInfo("python/bin/python3.13")
        info.size = len(payload)
        archive.addfile(info, io.BytesIO(payload))
        first = tarfile.TarInfo("python/bin/python3")
        first.type = tarfile.SYMTYPE
        first.linkname = "python3.13"
        archive.addfile(first)
        second = tarfile.TarInfo("python/bin/python")
        second.type = tarfile.SYMTYPE
        second.linkname = "python3"
        archive.addfile(second)
    chain_destination = tmp_path / "chain-extract"
    with tarfile.open(chain_archive, "r") as archive:
        SearXNGRuntimeManager._safe_extract(archive, chain_destination)
    assert (chain_destination / "python/bin/python3").read_bytes() == payload
    assert (chain_destination / "python/bin/python").read_bytes() == payload
    assert not (chain_destination / "python/bin/python").is_symlink()

    unsafe_archive = tmp_path / "unsafe-link.tar"
    with tarfile.open(unsafe_archive, "w") as archive:
        link = tarfile.TarInfo("source/escape")
        link.type = tarfile.SYMTYPE
        link.linkname = "../../outside.txt"
        archive.addfile(link)
    with tarfile.open(unsafe_archive, "r") as archive:
        with pytest.raises(SearXNGError, match="symbolic link outside"):
            SearXNGRuntimeManager._safe_extract(archive, tmp_path / "unsafe-extract")

    windows_link_archive = tmp_path / "windows-link.tar"
    with tarfile.open(windows_link_archive, "w") as archive:
        link = tarfile.TarInfo("source/escape")
        link.type = tarfile.SYMTYPE
        link.linkname = r"..\..\outside.txt"
        archive.addfile(link)
    with tarfile.open(windows_link_archive, "r") as archive:
        with pytest.raises(SearXNGError, match="unsafe symbolic link"):
            SearXNGRuntimeManager._safe_extract(archive, tmp_path / "windows-link-extract")


def test_start_uses_waitress_and_local_only_configuration(tmp_path):
    source = tmp_path / "source"
    (source / "searx").mkdir(parents=True)
    (source / "searx" / "webapp.py").write_text("", encoding="utf-8")
    python = tmp_path / "python"
    python.write_text("", encoding="utf-8")
    process = FakeProcess()
    probes = iter([
        FakeResponse(b"<html>ordinary local page</html>"),
        FakeResponse(b"<html>ordinary local page</html>"),
        FakeResponse(b"<html><title>SearXNG</title></html>"),
        FakeResponse(b"<html><title>SearXNG</title></html>"),
        FakeResponse(b"<html>ordinary local page</html>"),
    ])
    config = tmp_path / "config"
    SearXNGRuntimeManager.write_settings(config / "settings.yml", port=18901)
    manager = SearXNGRuntimeManager(
        root_dir=tmp_path,
        source_dir=source,
        python_executable=python,
        config_dir=config,
        base_url="127.0.0.1:18901",
        process_factory=lambda *a, **kw: process,
        command_runner=lambda *a, **kw: type("Result", (), {"returncode": 0, "stdout": "3.13\nTrue\nTrue\n"})(),
        opener=lambda request, timeout=1.5: next(probes),
        startup_timeout=0.1,
        poll_interval=0,
        sleeper=lambda _: None,
    )
    def process_factory(*args, **kwargs):
        process.args = args
        process.kwargs = kwargs
        return process

    manager._process_factory = process_factory
    manager.configure_worker_threads(4)
    result = manager.start()
    command = process.args[0]
    environment = process.kwargs["env"]
    assert result["action"] == "started_by_this_app"
    assert command[1:3] == ["-m", "waitress"]
    assert "--listen=127.0.0.1:18901" in command
    assert "--threads=4" in command
    assert command[-1] == "searx.webapp:app"
    assert environment["SEARXNG_BIND_ADDRESS"] == "127.0.0.1"
    assert environment["SEARXNG_SETTINGS_PATH"] == str(tmp_path / "config")
    manager.stop()
    assert process.terminated


def test_python_venv_executable_symlink_is_not_resolved_out_of_environment(tmp_path):
    source = tmp_path / "source"
    (source / "searx").mkdir(parents=True)
    (source / "searx" / "webapp.py").write_text("", encoding="utf-8")
    venv_dir = tmp_path / "venv"
    (venv_dir / "bin").mkdir(parents=True)
    target = tmp_path / "base-python"
    target.write_text("", encoding="utf-8")
    executable = venv_dir / "bin" / "python"
    executable.symlink_to(target)
    config = tmp_path / "config"
    SearXNGRuntimeManager.write_settings(config / "settings.yml")
    manager = SearXNGRuntimeManager(
        source_dir=source,
        python_executable=executable,
        config_dir=config,
        base_url="127.0.0.1:18888",
    )
    assert manager.python_executable == executable
    assert manager.python_executable != target


def _source_archive_bytes():
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        files = {
            "searxng-ac80ddb/searx/webapp.py": b"app = None\n",
            "searxng-ac80ddb/requirements.txt": b"flask==3.1.3\ngranian==2.8.9\ngranian[pname]==2.8.9\n",
            "searxng-ac80ddb/archive-test.dat": os.urandom(2048),
        }
        for name, payload in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))
    return buffer.getvalue()


def _make_fake_installer_manager(root_dir, *, venv_builder=None):
    archive_bytes = _source_archive_bytes()

    class ArchiveResponse(FakeResponse):
        def __init__(self):
            super().__init__(archive_bytes, headers={"Content-Length": str(len(archive_bytes))})
            self.offset = 0

        def read(self, size=-1):
            if size < 0:
                size = len(archive_bytes)
            chunk = archive_bytes[self.offset:self.offset + size]
            self.offset += len(chunk)
            return chunk

    def opener(request, timeout=30):
        if request.full_url == "https://github.com/searxng/searxng/archive/ac80ddb032691c723bdf0ecb4ab71848036a6cb7.tar.gz":
            return ArchiveResponse()
        return FakeResponse(b"<html><title>SearXNG</title></html>")

    def command_runner(command, **kwargs):
        joined = " ".join(command)
        if "sys.version" in joined:
            return type("Result", (), {"returncode": 0, "stdout": "3.13", "stderr": ""})()
        if "searx.webapp" in joined:
            return type("Result", (), {"returncode": 0, "stdout": "SearXNG and Waitress imports OK", "stderr": ""})()
        if "find_spec" in joined:
            return type("Result", (), {"returncode": 0, "stdout": "3.13.7\nTrue\nTrue\n", "stderr": ""})()
        return type("Result", (), {"returncode": 0, "stdout": "", "stderr": ""})()

    def build_venv(target):
        python = SearXNGRuntimeManager._venv_python(target)
        python.parent.mkdir(parents=True)
        python.write_text("fake python executable", encoding="utf-8")

    return SearXNGRuntimeManager(
        root_dir=root_dir,
        base_url="127.0.0.1:18911",
        opener=opener,
        command_runner=command_runner,
        venv_builder=venv_builder or build_venv,
    )


@pytest.mark.parametrize("failed_stage", ["venv", "settings"])
def test_installer_rolls_back_only_newly_promoted_paths(tmp_path, monkeypatch, failed_stage):
    root = tmp_path / "components"
    manager = _make_fake_installer_manager(root)
    original_rename = Path.rename
    if failed_stage == "venv":
        failed_destination = root / "venv"
    else:
        failed_destination = root / "config" / "settings.yml"

    def fail_selected_promotion(path, target):
        if Path(target) == failed_destination:
            raise OSError("simulated promotion failure")
        return original_rename(path, target)

    monkeypatch.setattr(Path, "rename", fail_selected_promotion)
    manager.start_install(approved=True)
    manager._installer_thread.join(timeout=5)

    assert not manager._installer_thread.is_alive()
    assert manager._install_job["state"] == "failed"
    assert "simulated promotion failure" in manager._install_job["error"]
    assert not manager.source_dir.exists()
    assert not (root / "venv").exists()
    assert not (root / "config" / "settings.yml").exists()
    assert not (root / "config").exists()
    assert not list(root.glob("searxng-install-*"))


def test_installer_keeps_valid_installation_when_service_start_fails(tmp_path, monkeypatch):
    manager = _make_fake_installer_manager(tmp_path / "components")

    def fail_service_start():
        raise SearXNGError("simulated service startup failure")

    monkeypatch.setattr(manager, "start", fail_service_start)
    manager.start_install(approved=True)
    manager._installer_thread.join(timeout=5)

    assert manager._install_job["state"] == "service_start_failed"
    assert manager._install_job["installed"] is True
    assert manager._install_job["service_started"] is False
    assert manager._install_job["error"] is None
    assert "simulated service startup failure" in manager._install_job["service_error"]
    assert manager.installed is True
    assert manager.source_dir.is_dir()
    assert (manager.root_dir / "venv").is_dir()
    assert (manager.config_dir / "settings.yml").is_file()


def test_shutdown_cancels_installer_subprocess_and_waits_for_cleanup(tmp_path):
    import os
    import time
    import venv

    archive_bytes = _source_archive_bytes()

    class ArchiveResponse(FakeResponse):
        def __init__(self):
            super().__init__(archive_bytes, headers={"Content-Length": str(len(archive_bytes))})
            self.offset = 0

        def read(self, size=-1):
            chunk = archive_bytes[self.offset:self.offset + size]
            self.offset += len(chunk)
            return chunk

    def opener(request, timeout=30):
        if request.full_url == "https://github.com/searxng/searxng/archive/ac80ddb032691c723bdf0ecb4ab71848036a6cb7.tar.gz":
            return ArchiveResponse()
        return FakeResponse(b"<html><title>SearXNG</title></html>")

    # Build a real, platform-native venv. A fake pip module sleeps when the
    # installer reaches dependency installation, giving shutdown a real child
    # process to terminate without trying to execute a shell script as a
    # Windows python.exe (which raises WinError 216).
    fake_modules = tmp_path / "fake_modules"
    fake_pip = fake_modules / "pip"
    fake_pip.mkdir(parents=True)
    (fake_pip / "__init__.py").write_text("", encoding="utf-8")
    (fake_pip / "__main__.py").write_text(
        "import time\ntime.sleep(60)\n",
        encoding="utf-8",
    )

    def build_venv(target):
        venv.EnvBuilder(with_pip=False).create(target)

    environment = dict(os.environ)
    existing_pythonpath = environment.get("PYTHONPATH", "")
    environment["PYTHONPATH"] = os.pathsep.join(
        part for part in (str(fake_modules), existing_pythonpath) if part
    )

    manager = SearXNGRuntimeManager(
        root_dir=tmp_path / "components",
        base_url="127.0.0.1:18911",
        opener=opener,
        venv_builder=build_venv,
        environ=environment,
    )
    manager.start_install(approved=True)
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline and manager._installer_process is None:
        time.sleep(0.02)

    process = manager._installer_process
    assert process is not None, manager._install_job.get("error")
    installer = manager._installer_thread
    assert installer is not None and installer.daemon is False

    manager.shutdown()

    assert not installer.is_alive()
    assert process.poll() is not None
    assert manager._install_job["state"] == "cancelled"
    assert not manager.source_dir.exists()
    assert not (manager.root_dir / "venv").exists()
    assert not (manager.config_dir / "settings.yml").exists()
    assert not list(manager.root_dir.glob("searxng-install-*"))


def test_approved_installer_downloads_pinned_source_into_private_venv(tmp_path):
    archive_bytes = _source_archive_bytes()
    req_contents = []
    commands = []
    pip_environments = []

    class ArchiveResponse(FakeResponse):
        def __init__(self):
            super().__init__(archive_bytes, headers={"Content-Length": str(len(archive_bytes))})
            self.offset = 0

        def read(self, size=-1):
            if size < 0:
                size = len(archive_bytes)
            chunk = archive_bytes[self.offset:self.offset + size]
            self.offset += len(chunk)
            return chunk

    def opener(request, timeout=30):
        if request.full_url == "https://github.com/searxng/searxng/archive/ac80ddb032691c723bdf0ecb4ab71848036a6cb7.tar.gz":
            return ArchiveResponse()
        return FakeResponse(b"<html><title>SearXNG</title></html>")

    def command_runner(command, **kwargs):
        commands.append(command)
        if "--version" in command:
            return type("Result", (), {"returncode": 0, "stdout": "Python 3.13.7"})()
        if "-r" in command:
            req_contents.append(Path(command[-1]).read_text(encoding="utf-8"))
            pip_environments.append(kwargs["env"])
            return type("Result", (), {"returncode": 0, "stdout": "", "stderr": ""})()
        joined = " ".join(command)
        if "sys.version" in joined:
            return type("Result", (), {"returncode": 0, "stdout": "3.13", "stderr": ""})()
        if "searx.webapp" in joined:
            return type("Result", (), {"returncode": 0, "stdout": "SearXNG and Waitress imports OK", "stderr": ""})()
        if "find_spec" in joined:
            return type("Result", (), {"returncode": 0, "stdout": "3.13.7\nTrue\nTrue\n", "stderr": ""})()
        return type("Result", (), {"returncode": 0, "stdout": "3.13.7", "stderr": ""})()

    def venv_builder(target):
        # Reuse the runtime's platform-specific virtual-environment layout.
        python = SearXNGRuntimeManager._venv_python(target)
        python.parent.mkdir(parents=True)
        python.write_text("fake python executable", encoding="utf-8")

    manager = SearXNGRuntimeManager(
        root_dir=tmp_path / "components",
        base_url="127.0.0.1:18911",
        opener=opener,
        command_runner=command_runner,
        venv_builder=venv_builder,
    )
    result = manager.start_install(approved=True)
    assert result["action"] == "started"
    manager._installer_thread.join(timeout=5)
    assert manager._install_job["state"] == "completed", manager._install_job.get("error")
    assert manager.installed is True
    assert (manager.source_dir / "searx" / "webapp.py").is_file()
    assert (manager.config_dir / "settings.yml").is_file()
    assert manager.python_executable.is_file()
    assert "granian" not in req_contents[0].lower()
    assert "waitress==3.0.2" in req_contents[0]
    assert pip_environments[0]["PIP_CERT"] == manager._certificate_bundle
    assert pip_environments[0]["SSL_CERT_FILE"] == manager._certificate_bundle
    generated_settings = (manager.config_dir / "settings.yml").read_text(encoding="utf-8")
    assert 'bind_address: "127.0.0.1"' in generated_settings
    assert "- json" in generated_settings
    assert "public_instance: false" in generated_settings
    assert manager._process is None  # An already-running local test endpoint was reused.


def test_installer_preserves_an_existing_settings_file(tmp_path):
    root = tmp_path / "components"
    config = root / "config"
    config.mkdir(parents=True)
    original = "user-owned settings file - do not overwrite"
    (config / "settings.yml").write_text(original, encoding="utf-8")
    manager = SearXNGRuntimeManager(root_dir=root)
    with pytest.raises(SearXNGError, match="partial SearXNG installation"):
        manager.start_install(approved=True)
    assert (config / "settings.yml").read_text(encoding="utf-8") == original
    assert manager._install_job is None


def test_waitress_ipv6_loopback_address_is_bracketed(tmp_path):
    source = tmp_path / "source"
    (source / "searx").mkdir(parents=True)
    (source / "searx" / "webapp.py").write_text("", encoding="utf-8")
    python = tmp_path / "python"
    python.write_text("", encoding="utf-8")
    config = tmp_path / "config"
    SearXNGRuntimeManager.write_settings(config / "settings.yml", port=18922)
    process = FakeProcess()
    probes = iter([
        FakeResponse(b"<html>not searx</html>"),
        FakeResponse(b"<html><title>SearXNG</title></html>"),
        FakeResponse(b"<html><title>SearXNG</title></html>"),
        FakeResponse(b"<html>not searx</html>"),
    ])

    def process_factory(*args, **kwargs):
        process.args, process.kwargs = args, kwargs
        return process

    manager = SearXNGRuntimeManager(
        root_dir=tmp_path,
        source_dir=source,
        python_executable=python,
        config_dir=config,
        base_url="[::1]:18922",
        process_factory=process_factory,
        command_runner=lambda *a, **kw: type("Result", (), {"returncode": 0, "stdout": "3.13\nTrue\nTrue\n"})(),
        opener=lambda request, timeout=1.5: next(probes),
        startup_timeout=0.1,
        poll_interval=0,
        sleeper=lambda _: None,
    )
    result = manager.start()
    assert result["action"] == "started_by_this_app"
    assert "--listen=[::1]:18922" in process.args[0]
    assert process.kwargs["env"]["SEARXNG_BIND_ADDRESS"] == "::1"
    manager.stop()


def test_runtime_status_reports_supplied_packaged_python_bootstrap(tmp_path):
    source = tmp_path / "source"
    (source / "searx").mkdir(parents=True)
    (source / "searx" / "webapp.py").write_text("", encoding="utf-8")
    python = tmp_path / "bootstrap" / "python3"
    python.parent.mkdir()
    python.write_text("runtime", encoding="utf-8")
    manager = SearXNGRuntimeManager(
        root_dir=tmp_path / "component",
        bootstrap_python=python,
        base_url="127.0.0.1:19991",
    )
    status = manager.status()
    assert status["bootstrap_python_path"] == str(python)
    assert status["bootstrap_python_available"] is True


def test_frozen_installer_refuses_to_fall_back_to_system_python(tmp_path, monkeypatch):
    import core.searxng_runtime.manager as runtime_module

    manager = SearXNGRuntimeManager(root_dir=tmp_path / "component", base_url="127.0.0.1:19992")
    monkeypatch.setattr(runtime_module.sys, "frozen", True, raising=False)
    result = manager.start_install(approved=True)
    assert result["action"] == "started"
    manager._installer_thread.join(timeout=3)
    assert manager._install_job["state"] == "failed"
    assert "missing its bundled Python" in manager._install_job["error"]
    assert not (manager.root_dir / "venv").exists()
