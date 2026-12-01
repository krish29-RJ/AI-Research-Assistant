"""Detect and manage a local Ollama server without taking over user services.

The manager only binds to loopback. It reuses an already-running Ollama server,
starts ``ollama serve`` only when needed, and stops only the exact child process
that this manager created. It never downloads models or runs installation
scripts. Missing installations are directed to Ollama's official download page.
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from core.runtime.paths import get_log_dir

OFFICIAL_DOWNLOAD_URL = "https://ollama.com/download"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 11434


class OllamaRuntimeError(RuntimeError):
    """Raised when the local Ollama runtime cannot be managed safely."""


def _platform_name(system: str | None = None) -> str:
    value = (system or platform.system()).lower()
    return {"darwin": "macos", "windows": "windows", "linux": "linux"}.get(value, value)


def _candidate_paths(
    *,
    system: str,
    environ: Mapping[str, str],
) -> list[Path]:
    """Return known native install locations without searching whole disks."""
    candidates: list[Path] = []
    if environ.get("OLLAMA_EXECUTABLE", "").strip():
        candidates.append(Path(environ["OLLAMA_EXECUTABLE"]).expanduser())

    home = Path(environ.get("HOME") or Path.home())
    if system == "darwin":
        candidates.extend([
            Path("/usr/local/bin/ollama"),
            Path("/opt/homebrew/bin/ollama"),
            Path("/Applications/Ollama.app/Contents/Resources/ollama"),
            home / ".ollama" / "ollama",
        ])
    elif system == "windows":
        local_app_data = Path(environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
        program_files = Path(environ.get("PROGRAMFILES") or "C:/Program Files")
        candidates.extend([
            local_app_data / "Programs" / "Ollama" / "ollama.exe",
            local_app_data / "Ollama" / "ollama.exe",
            program_files / "Ollama" / "ollama.exe",
        ])
    elif system == "linux":
        candidates.extend([
            Path("/usr/bin/ollama"),
            Path("/usr/local/bin/ollama"),
            Path("/opt/ollama/bin/ollama"),
            home / ".local" / "bin" / "ollama",
        ])
    return candidates


def find_ollama_executable(
    *,
    system: str | None = None,
    environ: Mapping[str, str] | None = None,
    which: Callable[[str], str | None] = shutil.which,
) -> str | None:
    """Find Ollama CLI through PATH or common official install locations."""
    env = os.environ if environ is None else environ
    selected_system = _platform_name(system)
    path_match = which("ollama")
    if path_match:
        resolved = Path(path_match).expanduser()
        if resolved.is_file():
            return str(resolved.resolve())

    for candidate in _candidate_paths(system=selected_system, environ=env):
        try:
            if candidate.is_file():
                return str(candidate.resolve())
        except OSError:
            continue
    return None


def _api_url(environ: Mapping[str, str]) -> str:
    """Accept only a loopback Ollama endpoint; do not probe hosted services."""
    configured = (
        environ.get("OLLAMA_HOST")
        or environ.get("OLLAMA_BASE_URL")
        or f"{DEFAULT_HOST}:{DEFAULT_PORT}"
    ).strip()
    if "://" not in configured:
        configured = f"http://{configured}"
    parsed = urlparse(configured)
    if parsed.scheme != "http" or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise OllamaRuntimeError("Ollama runtime management only supports a local loopback service.")
    if parsed.username or parsed.password or parsed.path not in ("", "/"):
        raise OllamaRuntimeError("OLLAMA_HOST must be a plain local host and port.")
    try:
        port = parsed.port or DEFAULT_PORT
    except ValueError as exc:
        raise OllamaRuntimeError("OLLAMA_HOST contains an invalid port.") from exc
    if not 1 <= port <= 65535:
        raise OllamaRuntimeError("OLLAMA_HOST contains an invalid port.")
    host = parsed.hostname
    authority = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
    return f"http://{authority}"


class OllamaRuntimeManager:
    """Read and control a local Ollama service while respecting process ownership."""

    def __init__(
        self,
        *,
        environ: Mapping[str, str] | None = None,
        system: str | None = None,
        executable_finder: Callable[[], str | None] | None = None,
        command_runner: Callable[..., Any] = subprocess.run,
        process_factory: Callable[..., subprocess.Popen] = subprocess.Popen,
        api_probe: Callable[[str], dict[str, Any]] | None = None,
        data_dir: str | Path | None = None,
        startup_timeout: float = 25.0,
        poll_interval: float = 0.25,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self.environ = dict(os.environ if environ is None else environ)
        self.system = _platform_name(system)
        self._executable_finder = executable_finder or (
            lambda: find_ollama_executable(system=self.system, environ=self.environ)
        )
        self._command_runner = command_runner
        self._process_factory = process_factory
        self._api_probe = api_probe or self._probe_api
        self._data_dir = Path(data_dir).expanduser().resolve() if data_dir else None
        self.startup_timeout = startup_timeout
        self.poll_interval = poll_interval
        self._sleep = sleeper
        self._process: subprocess.Popen | None = None
        self._log_file = None

    @staticmethod
    def _probe_api(base_url: str) -> dict[str, Any]:
        request = Request(f"{base_url}/api/version", method="GET")
        try:
            with urlopen(request, timeout=1.2) as response:
                import json
                data = json.loads(response.read().decode("utf-8"))
            if not isinstance(data, dict):
                return {"online": False, "error": "Invalid Ollama version response."}
            return {"online": True, "version": data.get("version")}
        except HTTPError as exc:
            return {"online": False, "error": f"Ollama returned HTTP {exc.code}."}
        except (URLError, TimeoutError, OSError, ValueError) as exc:
            return {"online": False, "error": str(exc)}

    def _find_executable(self) -> str | None:
        try:
            return self._executable_finder()
        except (OSError, ValueError):
            return None

    def _read_cli_version(self, executable: str | None) -> str | None:
        if not executable:
            return None
        try:
            completed = self._command_runner(
                [executable, "--version"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            if completed.returncode != 0:
                return None
            value = (completed.stdout or completed.stderr or "").strip()
            return value[-160:] if value else None
        except (OSError, subprocess.SubprocessError):
            return None

    def status(self) -> dict[str, Any]:
        """Return local installation and API state without starting anything."""
        base_url = _api_url(self.environ)
        executable = self._find_executable()
        api = self._api_probe(base_url)
        managed = self._process is not None and self._process.poll() is None
        cli_version = self._read_cli_version(executable) if executable else None
        online = bool(api.get("online"))
        installed = bool(executable or online)
        process_owner = "managed_by_this_app" if managed else "existing_user_service" if online else "not_running"
        if online:
            state = "running"
        elif executable:
            state = "installed_not_running"
        else:
            state = "installation_required"

        return {
            "platform": self.system,
            "state": state,
            "installed": installed,
            "executable_found": executable is not None,
            "executable_path": executable,
            "cli_version": cli_version,
            "api_online": online,
            "api_version": api.get("version"),
            "api_url": base_url,
            "process_owner": process_owner,
            "managed_by_this_app": managed,
            "can_stop": managed,
            "installation_required": not installed,
            "download_url": OFFICIAL_DOWNLOAD_URL if not installed else None,
            "message": (
                "Ollama is already running on this computer. This app will reuse it."
                if online else
                "Ollama is installed but its local service is not running."
                if executable else
                "Ollama was not detected. Use the official installer for this operating system."
            ),
        }

    def start(self) -> dict[str, Any]:
        """Reuse an existing Ollama service or launch an app-owned CLI process."""
        state = self.status()
        base_url = _api_url(self.environ)
        if state["api_online"]:
            return {**state, "action": "reused_existing_service"}
        executable = state["executable_path"]
        if not executable:
            return {**state, "action": "installation_required"}
        if self._process is not None and self._process.poll() is None:
            return {**state, "action": "already_starting"}

        log_dir = self._data_dir / "logs" if self._data_dir else get_log_dir()
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = log_dir / "ollama.log"
        self._log_file = log_path.open("ab")
        child_env = dict(self.environ)
        # Keep the configured loopback port, but never inherit an externally
        # exposed OLLAMA_HOST for a process launched by this application.
        parsed_api = urlparse(base_url)
        bind_host = parsed_api.hostname or DEFAULT_HOST
        bind_port = parsed_api.port or DEFAULT_PORT
        if ":" in bind_host:
            bind_host = f"[{bind_host}]"
        child_env["OLLAMA_HOST"] = f"{bind_host}:{bind_port}"
        kwargs: dict[str, Any] = {
            "stdin": subprocess.DEVNULL,
            "stdout": self._log_file,
            "stderr": subprocess.STDOUT,
            "env": child_env,
        }
        if self.system == "windows":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        else:
            kwargs["start_new_session"] = True

        try:
            self._process = self._process_factory([executable, "serve"], **kwargs)
        except (OSError, subprocess.SubprocessError) as exc:
            self._close_log()
            raise OllamaRuntimeError(f"Could not start the local Ollama service: {exc}") from exc

        deadline = time.monotonic() + self.startup_timeout
        base_url = _api_url(self.environ)
        while time.monotonic() < deadline:
            if self._process.poll() is not None:
                code = self._process.returncode
                # Another Ollama instance may have won the bind race. Reuse it
                # rather than reporting a false start failure or killing it.
                api = self._api_probe(base_url)
                self._forget_process()
                if api.get("online"):
                    return {**self.status(), "action": "reused_existing_service"}
                raise OllamaRuntimeError(
                    f"Ollama exited before its API became ready (exit code {code}). Check the local Ollama log."
                )
            api = self._api_probe(base_url)
            if api.get("online"):
                return {**self.status(), "action": "started_by_this_app"}
            self._sleep(self.poll_interval)

        self._terminate_owned_process()
        raise OllamaRuntimeError(
            f"Ollama did not become ready within {self.startup_timeout:g} seconds. Check the local Ollama log."
        )

    def stop(self) -> dict[str, Any]:
        """Stop only the exact ``ollama serve`` child process started by this manager."""
        if self._process is None:
            return {
                **self.status(),
                "action": "left_existing_service_running",
                "message": "This Ollama service was not started by this app, so it was left running.",
            }

        process = self._process
        if process.poll() is not None:
            self._forget_process()
            return {**self.status(), "action": "already_stopped"}

        self._terminate_owned_process()
        return {
            **self.status(),
            "action": "stopped_app_owned_service",
            "message": "Stopped only the Ollama process started by this app.",
        }

    def shutdown(self) -> None:
        """Called when the local backend exits; do not stop user-owned services."""
        if self._process is not None:
            self._terminate_owned_process()

    def _terminate_owned_process(self) -> None:
        process = self._process
        if process is None:
            return
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=4)
            except subprocess.TimeoutExpired:
                process.kill()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    pass
        self._forget_process()

    def _forget_process(self) -> None:
        self._process = None
        self._close_log()

    def _close_log(self) -> None:
        if self._log_file is not None:
            self._log_file.flush()
            self._log_file.close()
            self._log_file = None
