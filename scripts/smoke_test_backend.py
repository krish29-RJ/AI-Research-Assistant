#!/usr/bin/env python3
"""Launch a packaged backend sidecar and verify its local API/data paths."""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen


def reserve_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.bind(("127.0.0.1", 0))
        return int(server.getsockname()[1])


DEVICE_ASSESSMENT_TIMEOUT_SECONDS = 30.0


def get_json(url: str, timeout: float = 2.0):
    with urlopen(url, timeout=timeout) as response:
        return response.status, json.loads(response.read().decode("utf-8"))


def get_device_assessment(base_url: str):
    """Allow slow Windows PowerShell and local Ollama probes to finish."""
    return get_json(
        base_url + "/api/device-assessment",
        timeout=DEVICE_ASSESSMENT_TIMEOUT_SECONDS,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backend_directory", type=Path)
    args = parser.parse_args()
    backend_dir = args.backend_directory.expanduser().resolve()
    binary = backend_dir / ("ai-research-backend.exe" if os.name == "nt" else "ai-research-backend")
    if not binary.is_file():
        raise SystemExit(f"Packaged backend executable not found: {binary}")
    certifi_bundle = next(
        (path for path in backend_dir.rglob("cacert.pem") if "certifi" in path.parts),
        None,
    )
    if certifi_bundle is None or not certifi_bundle.is_file():
        raise SystemExit("Packaged backend is missing certifi's CA bundle; verified HTTPS downloads would fail.")
    python_path = (
        backend_dir / "python" / "python.exe"
        if os.name == "nt"
        else backend_dir / "python" / "bin" / "python3"
    )
    if not python_path.is_file():
        raise SystemExit(f"Bundled bootstrap Python is missing: {python_path}")

    port = reserve_port()
    with tempfile.TemporaryDirectory(prefix="ara-packaged-backend-smoke-") as data_directory:
        environment = dict(os.environ)
        environment.update({
            "AI_RESEARCH_ASSISTANT_DATA_DIR": data_directory,
            "AI_RESEARCH_ASSISTANT_PYTHON": str(python_path),
            "AI_RESEARCH_BACKEND_HOST": "127.0.0.1",
            "AI_RESEARCH_BACKEND_PORT": str(port),
            "AI_RESEARCH_DESKTOP_PARENT_PID": str(os.getpid()),
            "PYTHONUNBUFFERED": "1",
        })
        process = subprocess.Popen(
            [str(binary), "--host", "127.0.0.1", "--port", str(port)],
            cwd=str(backend_dir),
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            shell=False,
        )
        base_url = f"http://127.0.0.1:{port}"
        try:
            deadline = time.monotonic() + 35
            ready = False
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    output = process.stdout.read().decode("utf-8", errors="replace") if process.stdout else ""
                    raise RuntimeError(f"Backend exited with code {process.returncode}:\n{output[-6000:]}")
                try:
                    status, payload = get_json(base_url + "/api/runtime/health", timeout=1)
                    if status == 200 and payload.get("status") == "ready":
                        ready = True
                        break
                except (URLError, TimeoutError, OSError, ValueError):
                    time.sleep(0.25)
            if not ready:
                raise RuntimeError("Packaged backend did not become ready within 35 seconds.")

            status, homepage = get_json(base_url + "/api/runtime/health")
            assert status == 200 and homepage["service"] == "local-backend"

            with urlopen(base_url + "/", timeout=5) as response:
                homepage = response.read(300_000).decode("utf-8", errors="replace")
                assert response.status == 200 and "AI Research Assistant" in homepage
                assert "This API page is not the desktop app." in homepage
                assert "href='/dev'" in homepage

            with urlopen(base_url + "/dev", timeout=5) as response:
                dev_ui = response.read(300_000).decode("utf-8", errors="replace")
                assert response.status == 200 and 'id="pdfLibraryList"' in dev_ui

            status, assessment = get_device_assessment(base_url)
            assert status == 200 and "hardware" in assessment

            status, search_runtime = get_json(base_url + "/api/runtime/searxng")
            assert status == 200
            assert search_runtime["base_url"].startswith("http://127.0.0.1:")
            assert search_runtime["bootstrap_python_available"] is True
            assert Path(search_runtime["bootstrap_python_path"]).resolve() == python_path.resolve()

            history_database = Path(data_directory) / "research_history.sqlite3"
            if not history_database.is_file():
                raise RuntimeError("Packaged backend did not create its history database in the supplied app-data folder.")
            uploads = Path(data_directory) / "uploads"
            exports = Path(data_directory) / "exports"
            assert uploads.is_dir() and exports.is_dir()

            request = Request(
                base_url + "/api/runtime/searxng/install",
                data=b'{"approved":false}',
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                urlopen(request, timeout=5)
            except Exception as exc:
                from urllib.error import HTTPError
                if not isinstance(exc, HTTPError) or exc.code != 400:
                    raise
            else:
                raise RuntimeError("Unapproved SearXNG installation was not rejected.")
        except Exception as exc:
            if isinstance(exc, RuntimeError):
                raise
            raise RuntimeError(f"Packaged backend smoke test failed: {exc}") from exc
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=6)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=3)
            if process.stdout:
                process.stdout.close()

        try:
            get_json(base_url + "/api/runtime/health", timeout=0.5)
        except (URLError, TimeoutError, OSError):
            pass
        else:
            raise RuntimeError("The packaged backend port remained open after process shutdown.")

    print("Packaged backend smoke test passed:")
    print("- Local liveness endpoint")
    print("- Informational API root and explicit legacy /dev browser-UI route")
    print("- Packaged certifi CA bundle for verified HTTPS downloads")
    print("- Hardware assessment endpoint")
    print("- Local SearXNG runtime sees bundled Python bootstrap")
    print("- Local app-data database/uploads/exports")
    print("- Backend process exits and releases its local port")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
