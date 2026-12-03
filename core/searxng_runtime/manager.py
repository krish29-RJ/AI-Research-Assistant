"""Install and supervise a per-user, loopback-only SearXNG instance.

The desktop installer uses a pinned upstream source revision in a private
Python environment. Waitress is used as an experimental cross-platform WSGI
host because SearXNG currently documents Granian only for its container
installation. This manager never uses Docker, system services, sudo, or a
hosted/shared SearXNG endpoint.
"""

from __future__ import annotations

import json
import os
import platform
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Callable, Mapping

import certifi
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from core.runtime.paths import get_data_dir, get_log_dir
from research_tools.paths import restrict_private_permissions

SEARXNG_COMMIT = "ac80ddb032691c723bdf0ecb4ab71848036a6cb7"
SEARXNG_VERSION = "2026.11.30+ac80ddb"
SEARXNG_ARCHIVE_URL = f"https://github.com/searxng/searxng/archive/{SEARXNG_COMMIT}.tar.gz"
WAITRESS_VERSION = "3.0.2"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 18888
MAX_SOURCE_ARCHIVE_BYTES = 60 * 1024 * 1024


class SearXNGError(RuntimeError):
    """Raised when the local SearXNG component cannot be managed safely."""


class _InstallCancelled(SearXNGError):
    """Raised internally when an installation is cancelled cooperatively."""


def _platform_name(system: str | None = None) -> str:
    value = (system or platform.system()).lower()
    return {"darwin": "macos", "windows": "windows", "linux": "linux"}.get(value, value)


def _loopback_url(value: str) -> str:
    configured = value.strip()
    if "://" not in configured:
        configured = f"http://{configured}"
    parsed = urlparse(configured)
    if (
        parsed.scheme != "http"
        or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
        or parsed.username
        or parsed.password
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
    ):
        raise SearXNGError("SearXNG must use a plain local HTTP loopback address.")
    try:
        port = parsed.port or DEFAULT_PORT
    except ValueError as exc:
        raise SearXNGError("SearXNG has an invalid local port.") from exc
    if not 1 <= port <= 65535:
        raise SearXNGError("SearXNG has an invalid local port.")
    host = parsed.hostname
    authority = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
    return f"http://{authority}"


class SearXNGRuntimeManager:
    """Install, start, inspect and stop the app-owned local SearXNG process."""

    def __init__(
        self,
        *,
        environ: Mapping[str, str] | None = None,
        system: str | None = None,
        root_dir: str | Path | None = None,
        source_dir: str | Path | None = None,
        python_executable: str | Path | None = None,
        config_dir: str | Path | None = None,
        base_url: str | None = None,
        opener: Callable[..., Any] | None = None,
        process_factory: Callable[..., subprocess.Popen] = subprocess.Popen,
        command_runner: Callable[..., Any] | None = None,
        venv_builder: Callable[[Path], None] | None = None,
        bootstrap_python: str | Path | None = None,
        startup_timeout: float = 25.0,
        poll_interval: float = 0.25,
        sleeper: Callable[[float], None] = time.sleep,
        worker_threads: int = 2,
    ) -> None:
        self.environ = dict(os.environ if environ is None else environ)
        self.system = _platform_name(system)
        self.root_dir = Path(root_dir or (get_data_dir() / "components" / "searxng")).expanduser().resolve()
        configured_source = source_dir or self.environ.get("SEARXNG_SOURCE_DIR")
        self.source_dir = Path(configured_source).expanduser().resolve() if configured_source else self.root_dir / "source"
        configured_python = python_executable or self.environ.get("SEARXNG_PYTHON")
        if configured_python:
            # Do not resolve symlinks here: venv/bin/python commonly points
            # at the base interpreter, and resolving it escapes its site-packages.
            self.python_executable = Path(configured_python).expanduser()
            if not self.python_executable.is_absolute():
                self.python_executable = self.python_executable.absolute()
        else:
            self.python_executable = self._venv_python(self.root_dir / "venv")
        configured_settings = config_dir or self.environ.get("AI_RESEARCH_ASSISTANT_SEARXNG_CONFIG_DIR")
        self.config_dir = Path(configured_settings).expanduser().resolve() if configured_settings else self.root_dir / "config"
        self.base_url = _loopback_url(base_url or self.environ.get("SEARXNG_BASE_URL", f"{DEFAULT_HOST}:{DEFAULT_PORT}"))
        self._uses_default_opener = opener is None
        self._opener = opener or urlopen
        self._certificate_bundle = self._resolve_certificate_bundle()
        # Keep certificate verification enabled, but use a known CA bundle
        # when the host Python installation does not ship one (common on macOS).
        self._tls_context = ssl.create_default_context(cafile=self._certificate_bundle)
        self._process_factory = process_factory
        self._uses_default_command_runner = command_runner is None
        self._command_runner = command_runner or subprocess.run
        configured_bootstrap_python = bootstrap_python or self.environ.get("AI_RESEARCH_ASSISTANT_PYTHON") or self.environ.get("SEARXNG_BOOTSTRAP_PYTHON")
        self._bootstrap_python = Path(configured_bootstrap_python).expanduser() if configured_bootstrap_python else None
        if self._bootstrap_python is not None and not self._bootstrap_python.is_absolute():
            self._bootstrap_python = self._bootstrap_python.absolute()
        self._venv_builder = venv_builder
        self.startup_timeout = startup_timeout
        self.poll_interval = poll_interval
        self._sleep = sleeper
        if isinstance(worker_threads, bool) or not isinstance(worker_threads, int) or not 1 <= worker_threads <= 6:
            raise ValueError("worker_threads must be an integer between 1 and 6")
        self.worker_threads = worker_threads
        self._process: subprocess.Popen | None = None
        self._log_file = None
        self._lock = threading.RLock()
        self._installer_thread: threading.Thread | None = None
        self._installer_cancel = threading.Event()
        self._installer_process: subprocess.Popen | None = None
        self._installer_process_lock = threading.Lock()
        self._install_job: dict[str, Any] | None = None

    def _resolve_certificate_bundle(self) -> str:
        """Return a configured CA file or certifi's maintained CA bundle."""
        for variable in ("SSL_CERT_FILE", "PIP_CERT", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE"):
            configured = self.environ.get(variable)
            if configured:
                candidate = Path(configured).expanduser()
                if not candidate.is_file():
                    raise SearXNGError(
                        f"The certificate bundle configured by {variable} does not exist: {candidate}"
                    )
                return str(candidate.resolve())

        bundle = Path(certifi.where()).resolve()
        if not bundle.is_file():
            raise SearXNGError("The bundled certifi certificate file is missing; secure downloads cannot continue.")
        return str(bundle)

    def _trusted_network_environment(self) -> dict[str, str]:
        """Pass the verified CA bundle to pip and child processes without disabling TLS."""
        environment = dict(self.environ)
        environment.setdefault("SSL_CERT_FILE", self._certificate_bundle)
        environment.setdefault("REQUESTS_CA_BUNDLE", self._certificate_bundle)
        environment.setdefault("PIP_CERT", self._certificate_bundle)
        return environment

    def _open_request(self, request: Request, *, timeout: float):
        """Open HTTPS with the verified CA bundle; preserve injected test openers."""
        if self._uses_default_opener and request.full_url.lower().startswith("https://"):
            return self._opener(request, timeout=timeout, context=self._tls_context)
        return self._opener(request, timeout=timeout)

    @staticmethod
    def _venv_python(venv_dir: Path) -> Path:
        if os.name == "nt":
            return venv_dir / "Scripts" / "python.exe"
        return venv_dir / "bin" / "python"

    @property
    def installed(self) -> bool:
        return (
            (self.source_dir / "searx" / "webapp.py").is_file()
            and self.python_executable.is_file()
            and (self.config_dir / "settings.yml").is_file()
        )

    def _probe(self) -> dict[str, Any]:
        request = Request(self.base_url + "/", headers={"Accept": "text/html"}, method="GET")
        try:
            with self._open_request(request, timeout=1.5) as response:
                body = response.read(256 * 1024).decode("utf-8", errors="replace")
                content_type = response.headers.get("Content-Type", "")
                status = getattr(response, "status", 200)
            if status == 200 and "searxng" in body.lower() and "html" in content_type.lower():
                return {"online": True, "http_status": status}
            return {"online": False, "error": "The local port is responding, but it is not a SearXNG web page."}
        except HTTPError as exc:
            return {"online": False, "error": f"Local SearXNG returned HTTP {exc.code}."}
        except (URLError, TimeoutError, OSError, ValueError) as exc:
            return {"online": False, "error": str(exc)}

    def _check_python_install(self) -> dict[str, Any]:
        if not self.python_executable.is_file():
            return {"available": False, "version": None, "waitress_available": False}
        try:
            completed = self._command_runner(
                [str(self.python_executable), "-c", "import sys, importlib.util; print(sys.version.split()[0]); print(bool(importlib.util.find_spec('waitress'))); print(bool(importlib.util.find_spec('searx')))"],
                capture_output=True, text=True, timeout=6, check=False,
                env={**self.environ, "PYTHONPATH": str(self.source_dir)},
            )
            if completed.returncode != 0:
                return {"available": False, "version": None, "waitress_available": False}
            parts = (completed.stdout or "").strip().splitlines()
            version = parts[0] if parts else None
            waitress = len(parts) > 1 and parts[1].strip().lower() == "true"
            searx = len(parts) > 2 and parts[2].strip().lower() == "true"
            return {"available": bool(waitress and searx), "version": version, "waitress_available": waitress, "searx_available": searx}
        except (OSError, subprocess.SubprocessError):
            return {"available": False, "version": None, "waitress_available": False}

    def is_enabled(self) -> bool:
        """Return whether local SearXNG web search is enabled by the user."""
        pref_path = self.root_dir / "runtime_preferences.json"
        if not pref_path.is_file():
            return True
        try:
            data = json.loads(pref_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and "enabled" in data:
                return bool(data["enabled"])
        except (OSError, ValueError, TypeError):
            pass
        return True

    def set_enabled(self, enabled: bool) -> dict[str, Any]:
        """Persist SearXNG enabled preference and synchronize service state."""
        target = bool(enabled)
        self.root_dir.mkdir(parents=True, exist_ok=True)
        restrict_private_permissions(self.root_dir, is_dir=True)
        pref_path = self.root_dir / "runtime_preferences.json"
        pref_path.write_text(json.dumps({"enabled": target}), encoding="utf-8")
        restrict_private_permissions(pref_path, is_dir=False)
        if not target:
            return self.stop()
        if self.installed:
            return self.start()
        return {**self.status(), "action": "enabled"}

    def status(self) -> dict[str, Any]:
        api = self._probe()
        managed = self._process is not None and self._process.poll() is None
        enabled = self.is_enabled()
        python_info = self._check_python_install() if self.installed else {"available": False, "version": None, "waitress_available": False}
        if api.get("online"):
            state = "running" if enabled else "disabled_external_running"
        elif not enabled and self.installed:
            state = "disabled"
        elif self.installed and python_info.get("available"):
            state = "installed_not_running"
        elif self.installed:
            state = "runtime_incomplete"
        else:
            state = "installation_required"
        return {
            "platform": self.system,
            "state": state,
            "enabled": enabled,
            "installed": self.installed and bool(python_info.get("available")),
            "source_present": (self.source_dir / "searx" / "webapp.py").is_file(),
            "source_path": str(self.source_dir),
            "python_path": str(self.python_executable),
            "bootstrap_python_path": str(
                self._bootstrap_python or (Path(sys.executable) if not getattr(sys, "frozen", False) else "")
            ) if (self._bootstrap_python or not getattr(sys, "frozen", False)) else None,
            "bootstrap_python_available": bool(
                (self._bootstrap_python or (Path(sys.executable) if not getattr(sys, "frozen", False) else None))
                and (self._bootstrap_python or Path(sys.executable)).is_file()
            ),
            "python_version": python_info.get("version"),
            "waitress_available": bool(python_info.get("waitress_available")),
            "config_path": str(self.config_dir / "settings.yml"),
            "base_url": self.base_url,
            "api_online": bool(api.get("online")),
            "api_error": api.get("error"),
            "process_owner": "managed_by_this_app" if managed else "existing_user_service" if api.get("online") else "not_running",
            "managed_by_this_app": managed,
            "can_stop": managed,
            "installation_state": dict(self._install_job) if self._install_job else None,
            "message": (
                "The local SearXNG service is running and ready."
                if api.get("online") else
                "SearXNG is installed locally but its service is not running."
                if state == "installed_not_running" else
                "SearXNG source is present, but its local Python runtime is incomplete."
                if state == "runtime_incomplete" else
                "SearXNG is not installed in this user's application-data folder."
            ),
            "deployment_note": "Native Waitress hosting is experimental: SearXNG officially documents Granian only for its container installation. Docker is not required by this application, but Windows/Linux verification is still pending.",
            "version": SEARXNG_VERSION if self.installed else None,
        }

    def configure_worker_threads(self, worker_threads: int) -> None:
        """Set the thread count for the next app-managed SearXNG launch."""
        if isinstance(worker_threads, bool) or not isinstance(worker_threads, int) or not 1 <= worker_threads <= 6:
            raise ValueError("worker_threads must be an integer between 1 and 6")
        with self._lock:
            if self._process is not None and self._process.poll() is None:
                raise SearXNGError(
                    "Stop the app-managed SearXNG process before changing its worker count."
                )
            self.worker_threads = worker_threads

    def start(self) -> dict[str, Any]:
        """Reuse an existing local SearXNG service or launch our own process."""
        state = self.status()
        if state["api_online"]:
            return {**state, "action": "reused_existing_service"}
        if not state["installed"]:
            return {**state, "action": "installation_required"}
        with self._lock:
            if self._process is not None and self._process.poll() is None:
                return {**state, "action": "already_starting"}

            parsed = urlparse(self.base_url)
            host, port = parsed.hostname or DEFAULT_HOST, parsed.port or DEFAULT_PORT
            # Detect an actual listening service rather than attempting a second
            # bind. A bind-based probe can mistake a recently closed listener's
            # TIME_WAIT/reuse state for an active service and block our restart.
            # If a listener accepts a connection but did not identify as SearXNG
            # in _probe(), refuse to take over its port.
            try:
                with socket.create_connection((host, port), timeout=0.35):
                    raise SearXNGError(
                        f"Local port {port} is already in use by a service that did not identify itself as SearXNG."
                    )
            except SearXNGError:
                raise
            except OSError:
                # No process is listening. Let the actual child bind the port;
                # any genuine conflict will be reported by its startup result.
                pass

            log_dir = get_log_dir()
            log_dir.mkdir(parents=True, exist_ok=True)
            self._log_file = (log_dir / "searxng.log").open("ab")
            child_env = self._trusted_network_environment()
            child_env.update({
                "SEARXNG_SETTINGS_PATH": str(self.config_dir),
                "SEARXNG_DISABLE_ETC_SETTINGS": "true",
                "SEARXNG_BIND_ADDRESS": host,
                "SEARXNG_PORT": str(port),
                "PYTHONPATH": str(self.source_dir) + (os.pathsep + child_env["PYTHONPATH"] if child_env.get("PYTHONPATH") else ""),
            })
            listen_address = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
            command = [
                str(self.python_executable), "-m", "waitress",
                f"--listen={listen_address}", f"--threads={self.worker_threads}", "searx.webapp:app",
            ]
            kwargs: dict[str, Any] = {
                "cwd": str(self.source_dir), "env": child_env,
                "stdin": subprocess.DEVNULL, "stdout": self._log_file,
                "stderr": subprocess.STDOUT, "shell": False,
            }
            if os.name == "nt":
                kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            else:
                kwargs["start_new_session"] = True
            try:
                self._process = self._process_factory(command, **kwargs)
            except OSError as exc:
                self._close_log()
                raise SearXNGError(f"Could not start local SearXNG: {exc}") from exc

            deadline = time.monotonic() + self.startup_timeout
            while time.monotonic() < deadline:
                if self._process.poll() is not None:
                    exit_code = self._process.returncode
                    self._close_log()
                    self._process = None
                    raise SearXNGError(f"SearXNG stopped during startup (exit code {exit_code}). Check the local searxng.log file.")
                api = self._probe()
                if api.get("online"):
                    return {**self.status(), "action": "started_by_this_app"}
                self._sleep(self.poll_interval)
            self._terminate_managed_process()
            raise SearXNGError("SearXNG did not become ready before the startup timeout. Check the local searxng.log file.")

    def _close_log(self) -> None:
        if self._log_file is not None:
            try:
                self._log_file.close()
            except OSError:
                pass
            self._log_file = None

    def _terminate_managed_process(self) -> None:
        process = self._process
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)
        self._process = None
        self._close_log()

    def stop(self) -> dict[str, Any]:
        """Stop only the exact SearXNG child process launched by this manager."""
        with self._lock:
            if self._process is None or self._process.poll() is not None:
                self._process = None
                self._close_log()
                return {**self.status(), "action": "left_existing_service_running", "can_stop": False}
            self._terminate_managed_process()
        return {**self.status(), "action": "stopped_managed_process"}

    def _check_install_cancelled(self) -> None:
        if self._installer_cancel.is_set():
            raise _InstallCancelled("SearXNG installation was cancelled.")

    def _terminate_installer_process(self) -> None:
        """Terminate only the subprocess currently owned by the installer."""
        with self._installer_process_lock:
            with self._lock:
                process = self._installer_process
            if process is None or process.poll() is not None:
                return
            try:
                process.terminate()
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)
            except OSError:
                pass

    def _run_install_command(self, command: list[str], **kwargs: Any):
        """Run installer commands with shutdown-aware subprocess handling."""
        self._check_install_cancelled()
        if not self._uses_default_command_runner:
            return self._command_runner(command, **kwargs)

        timeout = kwargs.pop("timeout", None)
        check = bool(kwargs.pop("check", False))
        capture_output = bool(kwargs.pop("capture_output", False))
        text_mode = bool(kwargs.pop("text", False))
        if text_mode:
            kwargs["text"] = True
        if capture_output:
            kwargs.setdefault("stdout", subprocess.PIPE)
            kwargs.setdefault("stderr", subprocess.PIPE)
        kwargs.setdefault("stdin", subprocess.DEVNULL)
        process = subprocess.Popen(command, **kwargs)
        with self._installer_process_lock:
            with self._lock:
                self._installer_process = process
        started = time.monotonic()
        stdout = stderr = None
        try:
            while True:
                if self._installer_cancel.is_set():
                    self._terminate_installer_process()
                    self._check_install_cancelled()
                if timeout is not None and time.monotonic() - started >= timeout:
                    self._terminate_installer_process()
                    raise subprocess.TimeoutExpired(command, timeout)
                try:
                    stdout, stderr = process.communicate(timeout=0.1)
                    break
                except subprocess.TimeoutExpired:
                    continue
            self._check_install_cancelled()
            completed = subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
            if check and completed.returncode:
                raise subprocess.CalledProcessError(completed.returncode, command, output=stdout, stderr=stderr)
            return completed
        finally:
            with self._installer_process_lock:
                with self._lock:
                    if self._installer_process is process:
                        self._installer_process = None

    @staticmethod
    def _remove_created_path(path: Path) -> None:
        """Remove one path known to have been created by this install attempt."""
        try:
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            elif path.exists() or path.is_symlink():
                path.unlink()
        except OSError:
            pass

    def shutdown(self) -> None:
        """Cancel installation, wait for rollback, then stop the owned service."""
        with self._lock:
            self._installer_cancel.set()
            installer = self._installer_thread
        self._terminate_installer_process()
        if installer is not None and installer is not threading.current_thread():
            installer.join()
        self.stop()

    def start_install(self, *, approved: bool) -> dict[str, Any]:
        """Start installation from a pinned upstream source archive after approval."""
        if approved is not True:
            raise SearXNGError("Explicit user approval is required before installing SearXNG.")
        if self.system not in {"macos", "windows", "linux"}:
            raise SearXNGError("This operating system is outside the current SearXNG desktop target.")
        if platform.machine().lower() not in {"x86_64", "amd64", "aarch64", "arm64"}:
            raise SearXNGError("This CPU architecture is not in the current SearXNG target.")
        if self.installed and self._check_python_install().get("available"):
            return {"action": "already_installed", "state": self.status()}
        if self.source_dir.exists() or self.python_executable.exists() or (self.config_dir / "settings.yml").exists():
            raise SearXNGError("A partial SearXNG installation or settings file already exists. Inspect it before retrying; existing component files will not be overwritten.")
        with self._lock:
            if self._installer_thread is not None and self._installer_thread.is_alive():
                raise SearXNGError("SearXNG installation is already in progress.")
            self._installer_cancel.clear()
            self._install_job = {
                "state": "preparing", "stage": "Preparing local installation",
                "progress_percent": 0, "downloaded_bytes": 0,
                "total_bytes": None, "error": None, "service_error": None,
                "installed": False, "service_started": None,
                "source_revision": SEARXNG_COMMIT,
            }
            self._installer_thread = threading.Thread(
                target=self._install_worker,
                name="searxng-local-installer", daemon=False,
            )
            self._installer_thread.start()
            return {"action": "started", "installation": dict(self._install_job)}

    def _set_install(self, **changes: Any) -> None:
        with self._lock:
            if self._install_job is not None:
                self._install_job.update(changes)

    @staticmethod
    def _safe_extract(archive: tarfile.TarFile, destination: Path) -> None:
        """Extract only in-tree paths; materialize safe symlinks as copies.

        Copying link targets instead of creating OS symlinks keeps the pinned
        source install usable on Windows without developer-mode/admin privileges.
        """
        root = destination.resolve()
        members = archive.getmembers()
        members_by_name: dict[str, tarfile.TarInfo] = {}
        symlink_targets: list[tuple[tarfile.TarInfo, str]] = []
        regular_members: list[tarfile.TarInfo] = []

        for member in members:
            if "\\" in member.name:
                raise SearXNGError("The SearXNG source archive contains a non-portable path separator.")
            name = PurePosixPath(member.name)
            windows_name = PureWindowsPath(member.name)
            if (
                name.is_absolute()
                or windows_name.is_absolute()
                or windows_name.drive
                or ".." in name.parts
                or ".." in windows_name.parts
                or member.isdev()
            ):
                raise SearXNGError("The SearXNG source archive contains an unsafe path or device entry.")
            if member.name in members_by_name:
                raise SearXNGError("The SearXNG source archive contains duplicate paths.")
            members_by_name[member.name] = member

            target = (destination / Path(*name.parts)).resolve()
            if target != root and root not in target.parents:
                raise SearXNGError("The SearXNG source archive attempted to write outside its installation folder.")

            if member.issym():
                link = PurePosixPath(member.linkname)
                windows_link = PureWindowsPath(member.linkname)
                if (
                    "\\" in member.linkname
                    or link.is_absolute()
                    or windows_link.is_absolute()
                    or windows_link.drive
                ):
                    raise SearXNGError("The SearXNG source archive contains an absolute or unsafe symbolic link.")
                resolved_parts = list(name.parts[:-1])
                for part in link.parts:
                    if part in ("", "."):
                        continue
                    if part == "..":
                        if not resolved_parts:
                            raise SearXNGError("The SearXNG source archive contains a symbolic link outside its installation folder.")
                        resolved_parts.pop()
                    else:
                        resolved_parts.append(part)
                if not resolved_parts:
                    raise SearXNGError("The SearXNG source archive contains an invalid symbolic link target.")
                target_name = PurePosixPath(*resolved_parts).as_posix()
                symlink_targets.append((member, target_name))
            elif member.islnk():
                raise SearXNGError("The SearXNG source archive contains an unsupported hard link.")
            elif member.isdir() or member.isfile():
                regular_members.append(member)
            else:
                raise SearXNGError("The SearXNG source archive contains an unsupported special file entry.")

        # Resolve symlink chains (the portable CPython archives link names
        # such as python3 -> python3.13) and reject cycles or escaping targets.
        symlink_map = dict((member.name, target) for member, target in symlink_targets)

        def resolve_link_target(target_name: str) -> str:
            visited: set[str] = set()
            current = target_name
            while current in symlink_map:
                if current in visited:
                    raise SearXNGError("The SearXNG source archive contains a cyclic symbolic link.")
                visited.add(current)
                current = symlink_map[current]
            target_member = members_by_name.get(current)
            if target_member is None or not (target_member.isdir() or target_member.isfile()):
                raise SearXNGError("A SearXNG symbolic link does not point to an archived regular file or directory.")
            return current

        resolved_symlinks = [
            (link_member, resolve_link_target(target_name))
            for link_member, target_name in symlink_targets
        ]

        # No symlink entries are passed to tarfile. The remaining paths have
        # already been validated and are additionally filtered by modern Python.
        if hasattr(tarfile, "data_filter"):
            archive.extractall(destination, members=regular_members, filter="data")
        else:
            archive.extractall(destination, members=regular_members)

        for link_member, target_name in resolved_symlinks:
            link_path = destination / Path(*PurePosixPath(link_member.name).parts)
            target_path = destination / Path(*PurePosixPath(target_name).parts)
            if not target_path.exists():
                raise SearXNGError("A SearXNG symbolic link target was not created during extraction.")
            link_path.parent.mkdir(parents=True, exist_ok=True)
            if target_path.is_dir():
                shutil.copytree(target_path, link_path, symlinks=False)
            elif target_path.is_file():
                shutil.copy2(target_path, link_path)
            else:
                raise SearXNGError("A SearXNG symbolic link target has an unsupported file type.")

    def _download_source(self, archive_path: Path) -> None:
        request = Request(SEARXNG_ARCHIVE_URL, headers={"User-Agent": "AI-Research-Assistant/0.1"})
        downloaded = 0
        with self._open_request(request, timeout=30) as response, archive_path.open("wb") as output:
            header_size = response.headers.get("Content-Length")
            try:
                total = int(header_size) if header_size else None
            except ValueError:
                total = None
            if total is not None and total > MAX_SOURCE_ARCHIVE_BYTES:
                raise SearXNGError("The upstream source archive is larger than the allowed 60 MB limit.")
            self._set_install(state="downloading", stage="Downloading pinned SearXNG source", total_bytes=total, progress_percent=5)
            while True:
                self._check_install_cancelled()
                block = response.read(64 * 1024)
                if not block:
                    break
                downloaded += len(block)
                if downloaded > MAX_SOURCE_ARCHIVE_BYTES:
                    raise SearXNGError("The upstream source archive exceeded the 60 MB download limit.")
                output.write(block)
                percent = 5 + round(15 * downloaded / total) if total else min(20, 5 + downloaded // (1024 * 1024))
                self._set_install(downloaded_bytes=downloaded, progress_percent=min(20, percent))
        if downloaded < 1024:
            raise SearXNGError("The downloaded SearXNG source archive is empty or incomplete.")

    def _install_worker(self) -> None:
        temp_root: Path | None = None
        promoted_paths: list[Path] = []
        created_config_dir = False
        installation_committed = False
        try:
            self.root_dir.mkdir(parents=True, exist_ok=True)
            self._check_install_cancelled()
            if self.source_dir.exists() or self.python_executable.exists():
                raise SearXNGError("A partial SearXNG installation already exists. Inspect it before trying again; existing component files will not be overwritten.")
            if (self.config_dir / "settings.yml").exists():
                raise SearXNGError("A SearXNG settings.yml already exists at the selected configuration path. It was left untouched; choose a fresh app-managed configuration folder or inspect it manually.")

            if getattr(sys, "frozen", False):
                if self._bootstrap_python is None or not self._bootstrap_python.is_file():
                    raise SearXNGError("The packaged application is missing its bundled Python 3.10–3.13 bootstrap runtime. Reinstall a complete application package; the app will not depend on a separately installed system Python.")
                base_python = self._bootstrap_python
            else:
                base_python = self._bootstrap_python or Path(sys.executable)
            try:
                version_result = self._run_install_command(
                    [str(base_python), "-c", "import sys; print('%d.%d' % sys.version_info[:2])"],
                    capture_output=True, text=True, timeout=5, check=True,
                )
                version_parts = (version_result.stdout or "").strip().split(".")
                major_minor = tuple(int(part) for part in version_parts[:2])
            except _InstallCancelled:
                raise
            except Exception as exc:
                raise SearXNGError(f"Could not identify the local Python runtime: {exc}") from exc
            if not ((3, 10) <= major_minor <= (3, 13)):
                raise SearXNGError("SearXNG's current packaged dependency set is being targeted with Python 3.10–3.13. Install Python 3.13 or use a compatible bundled runtime.")

            self._check_install_cancelled()
            temp_root = Path(tempfile.mkdtemp(prefix="searxng-install-", dir=self.root_dir))
            archive_path = temp_root / "searxng.tar.gz"
            extraction_dir = temp_root / "source"
            extraction_dir.mkdir()
            self._download_source(archive_path)

            self._set_install(state="extracting", stage="Checking and extracting source archive", progress_percent=23)
            self._check_install_cancelled()
            with tarfile.open(archive_path, "r:gz") as archive:
                self._safe_extract(archive, extraction_dir)
            extracted = [path for path in extraction_dir.iterdir() if path.is_dir()]
            if len(extracted) != 1 or not (extracted[0] / "searx" / "webapp.py").is_file():
                raise SearXNGError("The pinned source archive did not contain the expected SearXNG application.")
            staged_source = extracted[0]

            self._set_install(state="creating_environment", stage="Creating a private SearXNG Python environment", progress_percent=30)
            self._check_install_cancelled()
            staged_venv = temp_root / "venv"
            if self._venv_builder is not None:
                self._venv_builder(staged_venv)
            else:
                venv_result = self._run_install_command(
                    [str(base_python), "-m", "venv", str(staged_venv)],
                    cwd=str(staged_source), env={**self._trusted_network_environment(), "PIP_NO_INPUT": "1"},
                    capture_output=True, text=True, timeout=180, check=False,
                )
                if venv_result.returncode != 0:
                    detail = (venv_result.stderr or venv_result.stdout or "").strip()[-800:]
                    raise SearXNGError(f"Could not create the private Python environment: {detail}")
            python_path = self._venv_python(staged_venv)
            if not python_path.is_file():
                raise SearXNGError("The local SearXNG Python environment was not created successfully.")

            self._check_install_cancelled()
            requirements = staged_source / "requirements.txt"
            filtered = []
            for line in requirements.read_text(encoding="utf-8").splitlines():
                requirement = line.split("#", 1)[0].strip()
                if requirement and not requirement.lower().startswith("granian"):
                    filtered.append(requirement)
            filtered.append(f"waitress=={WAITRESS_VERSION}")
            requirements_path = temp_root / "requirements-local.txt"
            requirements_path.write_text("\n".join(filtered) + "\n", encoding="utf-8")
            self._set_install(state="installing_dependencies", stage="Installing pinned SearXNG dependencies locally", progress_percent=38)
            install_log = (get_log_dir() / "searxng-install.log").open("ab")
            try:
                completed = self._run_install_command(
                    [str(python_path), "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "--retries", "2", "--timeout", "30", "-r", str(requirements_path)],
                    cwd=str(staged_source), env={**self._trusted_network_environment(), "PIP_NO_INPUT": "1"},
                    stdout=install_log, stderr=subprocess.STDOUT,
                    timeout=20 * 60, check=False,
                )
            finally:
                install_log.close()
            if completed.returncode != 0:
                raise SearXNGError("Installing SearXNG dependencies failed. See logs/searxng-install.log; the application did not change system packages or require administrator permission.")

            self._set_install(state="configuring", stage="Checking the local runtime and creating private settings", progress_percent=88)
            self._check_install_cancelled()
            staged_config = temp_root / "config"
            staged_config.mkdir()
            self.write_settings(staged_config / "settings.yml", port=urlparse(self.base_url).port or DEFAULT_PORT)
            import_environment = {
                **self._trusted_network_environment(),
                "PYTHONPATH": str(staged_source),
                "SEARXNG_SETTINGS_PATH": str(staged_config),
                "SEARXNG_DISABLE_ETC_SETTINGS": "true",
            }
            check = self._run_install_command(
                [str(python_path), "-c", "import searx.webapp, waitress; print('SearXNG and Waitress imports OK')"],
                cwd=str(staged_source), env=import_environment,
                capture_output=True, text=True, timeout=30, check=False,
            )
            if check.returncode != 0:
                raise SearXNGError("SearXNG's local Python runtime did not pass its import check. Review the local installation log.")

            # Promote only into empty destinations, recording every path this
            # invocation creates so a failed later rename can be rolled back.
            self._check_install_cancelled()
            with self._lock:
                self._check_install_cancelled()
                if self.source_dir.exists() or (self.root_dir / "venv").exists() or (self.config_dir / "settings.yml").exists():
                    raise SearXNGError("The SearXNG install destination changed while setup was running; no existing component was overwritten.")
                if not self.config_dir.exists():
                    self.config_dir.mkdir(parents=True, exist_ok=False)
                    created_config_dir = True
                staged_source.rename(self.source_dir)
                promoted_paths.append(self.source_dir)
                self._check_install_cancelled()
                staged_venv.rename(self.root_dir / "venv")
                promoted_paths.append(self.root_dir / "venv")
                self._check_install_cancelled()
                (staged_config / "settings.yml").rename(self.config_dir / "settings.yml")
                promoted_paths.append(self.config_dir / "settings.yml")
                self.python_executable = self._venv_python(self.root_dir / "venv")
                installation_committed = True

            self._set_install(state="installed", stage="SearXNG installed locally; starting its service", progress_percent=100, error=None, installed=True)
            if self._installer_cancel.is_set():
                self._set_install(state="installed_not_started", stage="SearXNG installed; service start skipped during shutdown", installed=True, service_started=False)
                return
            try:
                start_result = self.start()
            except Exception as exc:
                self._set_install(state="service_start_failed", stage="SearXNG installed, but its service did not start", progress_percent=100, installed=True, service_started=False, service_error=str(exc), error=None)
            else:
                self._set_install(state="completed", stage="SearXNG installed and service ready", progress_percent=100, installed=True, service_started=True, service_action=start_result.get("action"), error=None, service_error=None)
        except _InstallCancelled as exc:
            self._set_install(state="cancelled", stage="Installation cancelled and temporary files cleaned up", error=str(exc))
        except Exception as exc:
            self._set_install(state="failed", stage="Installation stopped", error=str(exc), installed=installation_committed)
        finally:
            if not installation_committed:
                for path in reversed(promoted_paths):
                    self._remove_created_path(path)
                if created_config_dir:
                    try:
                        self.config_dir.rmdir()
                    except OSError:
                        pass
            if temp_root is not None:
                shutil.rmtree(temp_root, ignore_errors=True)

    @staticmethod
    def write_settings(path: str | Path, *, port: int = DEFAULT_PORT) -> Path:
        """Write minimal private settings, binding only to loopback."""
        settings_path = Path(path)
        settings_path.parent.mkdir(parents=True, exist_ok=True)
        secret = secrets.token_hex(32)
        content = f'''# Generated locally by AI Research Assistant. Do not share this file.
use_default_settings: true

general:
  debug: false
  instance_name: "AI Research Assistant Local Search"
  contact_url: "https://github.com/searxng/searxng/issues"

search:
  formats:
    - html
    - json

server:
  bind_address: "127.0.0.1"
  port: {int(port)}
  base_url: false
  limiter: false
  public_instance: false
  secret_key: "{secret}"
  image_proxy: false

valkey:
  url: false
'''
        try:
            with settings_path.open("x", encoding="utf-8") as output:
                output.write(content)
        except FileExistsError as exc:
            raise SearXNGError("The existing SearXNG settings file was not overwritten.") from exc
        try:
            settings_path.chmod(0o600)
        except OSError:
            pass
        return settings_path

