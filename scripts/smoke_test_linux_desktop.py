#!/usr/bin/env python3
"""Launch a packaged Linux Flutter app headlessly and verify backend shutdown."""
from __future__ import annotations

import argparse
import ctypes
import ctypes.util
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen


WINDOW_TITLE = "AI Research Assistant"


def _backend_port_from_arguments(arguments: list[str]) -> int | None:
    try:
        index = arguments.index("--port")
        port = int(arguments[index + 1])
    except (ValueError, IndexError):
        return None
    return port if 1 <= port <= 65535 else None


def _parent_pid_from_status(status_text: str) -> int | None:
    for line in status_text.splitlines():
        if line.startswith("PPid:"):
            try:
                return int(line.split(":", 1)[1].strip())
            except ValueError:
                return None
    return None


def _process_matches_executable(
    process_executable: Path,
    arguments: list[str],
    expected_executable: Path,
) -> bool:
    """Match an executable even when an emulator fronts the Linux process."""
    try:
        if os.path.samefile(process_executable, expected_executable):
            return True
    except OSError:
        # /proc/<pid>/exe can point to an emulator (for example, Rosetta) or
        # disappear while a short-lived process exits. Check the invoked path
        # below, while the caller still verifies the parent PID and port.
        pass

    if not arguments:
        return False
    try:
        invoked_executable = Path(arguments[0]).resolve(strict=True)
        return invoked_executable == expected_executable.resolve(strict=True)
    except (OSError, RuntimeError):
        return False


def _find_backend_port(backend_executable: Path, *, expected_parent_pid: int) -> int | None:
    """Find the exact backend child owned by this Flutter process."""
    proc_root = Path("/proc")
    try:
        entries = list(proc_root.iterdir())
    except OSError:
        return None
    for entry in entries:
        if not entry.name.isdigit():
            continue
        try:
            process_status = (entry / "status").read_text(encoding="utf-8", errors="replace")
            if _parent_pid_from_status(process_status) != expected_parent_pid:
                continue
            raw_arguments = (entry / "cmdline").read_bytes()
            arguments = [part.decode("utf-8", errors="replace") for part in raw_arguments.split(b"\0") if part]
            if not _process_matches_executable(entry / "exe", arguments, backend_executable):
                continue
            port = _backend_port_from_arguments(arguments)
            if port is not None:
                return port
        except (FileNotFoundError, PermissionError, ProcessLookupError, OSError):
            continue
    return None


def check_flutter_shared_libraries(bundle: Path) -> None:
    """Fail early on unresolved ELF dependencies and dynamically loaded GLESv2."""
    try:
        ctypes.CDLL("libGLESv2.so.2")
    except OSError as exc:
        raise RuntimeError(
            "Flutter's OpenGL ES runtime is missing libGLESv2.so.2; "
            "install the libgles2 system package."
        ) from exc

    flutter_library = bundle / "lib" / "libflutter_linux_gtk.so"
    if not flutter_library.is_file():
        raise RuntimeError(f"Flutter Linux shared library is missing: {flutter_library}")
    result = subprocess.run(
        ["ldd", str(flutter_library)],
        check=False,
        capture_output=True,
        text=True,
        timeout=20,
    )
    output = f"{result.stdout}\n{result.stderr}".strip()
    if result.returncode != 0:
        raise RuntimeError(f"Could not inspect Flutter shared-library dependencies:\n{output}")
    missing = [line.strip() for line in output.splitlines() if "not found" in line]
    if missing:
        raise RuntimeError(
            "Flutter has unresolved Linux runtime libraries:\n" + "\n".join(missing)
        )


def _backend_log_files(home: Path) -> list[Path]:
    return [path for path in home.rglob("backend.log") if path.is_file()]


def _read_backend_logs(home: Path) -> str:
    parts = []
    for path in _backend_log_files(home):
        try:
            parts.append(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
    return "\n".join(parts)


def _health_ready(url: str) -> bool:
    try:
        with urlopen(url, timeout=1) as response:
            if response.status != 200:
                return False
            payload = json.loads(response.read().decode("utf-8"))
            return payload.get("status") == "ready"
    except (URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError):
        return False


def _port_is_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.25):
            return True
    except OSError:
        return False


def _window_ids() -> list[str]:
    """Find the visible Flutter window by its actual GTK title."""
    result = subprocess.run(
        ["xdotool", "search", "--onlyvisible", "--name", WINDOW_TITLE],
        check=False,
        capture_output=True,
        text=True,
        timeout=5,
    )
    if result.returncode not in (0, 1):
        raise RuntimeError(f"xdotool could not inspect the Flutter window: {result.stderr.strip()}")
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


class _XClientMessageEvent(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_int),
        ("serial", ctypes.c_ulong),
        ("send_event", ctypes.c_int),
        ("display", ctypes.c_void_p),
        ("window", ctypes.c_ulong),
        ("message_type", ctypes.c_ulong),
        ("format", ctypes.c_int),
        ("data", ctypes.c_long * 5),
    ]


class _XEvent(ctypes.Union):
    _fields_ = [
        ("type", ctypes.c_int),
        ("xclient", _XClientMessageEvent),
        ("pad", ctypes.c_long * 24),
    ]


def _request_window_close(window_id: int) -> None:
    """Send the ICCCM WM_DELETE_WINDOW request without destroying the X11 window."""
    library_name = ctypes.util.find_library("X11")
    if not library_name:
        raise RuntimeError("Could not find the X11 client library to request a graceful window close.")

    x11 = ctypes.CDLL(library_name)
    x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    x11.XInternAtom.restype = ctypes.c_ulong
    x11.XSendEvent.argtypes = [
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.c_int,
        ctypes.c_long,
        ctypes.POINTER(_XEvent),
    ]
    x11.XSendEvent.restype = ctypes.c_int
    x11.XFlush.argtypes = [ctypes.c_void_p]
    x11.XFlush.restype = ctypes.c_int
    x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
    x11.XCloseDisplay.restype = ctypes.c_int

    display = x11.XOpenDisplay(None)
    if not display:
        raise RuntimeError("Could not connect to the X11 display to request a graceful window close.")

    try:
        wm_protocols = x11.XInternAtom(display, b"WM_PROTOCOLS", 0)
        wm_delete_window = x11.XInternAtom(display, b"WM_DELETE_WINDOW", 0)
        event = _XEvent()
        client_message = event.xclient
        client_message.type = 33  # ClientMessage
        client_message.send_event = 1
        client_message.display = display
        client_message.window = window_id
        client_message.message_type = wm_protocols
        client_message.format = 32
        client_message.data[0] = wm_delete_window
        client_message.data[1] = 0  # CurrentTime

        if not x11.XSendEvent(display, window_id, 0, 0, ctypes.byref(event)):
            raise RuntimeError(f"X11 rejected the graceful close request for window {window_id}.")
        x11.XFlush(display)
    finally:
        x11.XCloseDisplay(display)


def _visible_window_details() -> list[str]:
    """Describe visible X11 windows to make headless startup failures actionable."""
    result = subprocess.run(
        ["xdotool", "search", "--onlyvisible", "--name", ".*"],
        check=False,
        capture_output=True,
        text=True,
        timeout=5,
    )
    if result.returncode == 1:
        return []
    if result.returncode != 0:
        raise RuntimeError(
            f"xdotool could not enumerate visible windows: {result.stderr.strip()}"
        )

    details = []
    for window_id in (line.strip() for line in result.stdout.splitlines()):
        if not window_id:
            continue
        name = subprocess.run(
            ["xdotool", "getwindowname", window_id],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
        window_class = subprocess.run(
            ["xdotool", "getwindowclassname", window_id],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
        window_pid = subprocess.run(
            ["xdotool", "getwindowpid", window_id],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
        details.append(
            f"id={window_id} "
            f"title={name.stdout.strip() if name.returncode == 0 else '<unavailable>'!r} "
            f"class={window_class.stdout.strip() if window_class.returncode == 0 else '<unavailable>'!r} "
            f"pid={window_pid.stdout.strip() if window_pid.returncode == 0 else '<unavailable>'}"
        )
    return details


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle_directory", type=Path)
    args = parser.parse_args()

    if not sys.platform.startswith("linux"):
        raise SystemExit("The Linux desktop smoke test must run on Linux.")
    if not os.environ.get("DISPLAY"):
        raise SystemExit("No X11 display is available; run this test through xvfb-run.")
    for command in ("ldd", "xdotool"):
        if shutil.which(command) is None:
            raise SystemExit(f"Required Linux smoke-test command is missing: {command}")

    bundle = args.bundle_directory.expanduser().resolve()
    launcher = bundle / "ai_research_assistant"
    backend = bundle / "backend" / "ai-research-backend"
    bundled_python = bundle / "backend" / "python" / "bin" / "python3"
    for required in (launcher, backend, bundled_python):
        if not required.is_file():
            raise SystemExit(f"Required packaged Linux executable is missing: {required}")
        if not os.access(required, os.X_OK):
            raise SystemExit(f"Required packaged Linux executable is not executable: {required}")

    check_flutter_shared_libraries(bundle)

    with tempfile.TemporaryDirectory(prefix="ara-linux-desktop-smoke-") as temporary:
        temp_root = Path(temporary)
        home = temp_root / "home"
        data_home = home / ".local" / "share"
        config_home = home / ".config"
        cache_home = home / ".cache"
        for directory in (home, data_home, config_home, cache_home):
            directory.mkdir(parents=True, exist_ok=True)

        environment = dict(os.environ)
        environment.update({
            "HOME": str(home),
            "XDG_DATA_HOME": str(data_home),
            "XDG_CONFIG_HOME": str(config_home),
            "XDG_CACHE_HOME": str(cache_home),
            "LIBGL_ALWAYS_SOFTWARE": "1",
            "GDK_BACKEND": "x11",
            "PYTHONUNBUFFERED": "1",
        })
        ui_output = temp_root / "flutter-launcher.log"
        port: int | None = None
        process: subprocess.Popen[bytes] | None = None

        try:
            with ui_output.open("wb") as output:
                process = subprocess.Popen(
                    [str(launcher)],
                    cwd=str(bundle),
                    env=environment,
                    stdin=subprocess.DEVNULL,
                    stdout=output,
                    stderr=subprocess.STDOUT,
                    start_new_session=False,
                )

                deadline = time.monotonic() + 50
                window_found = False
                backend_process_found = False
                backend_health_ready = False
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        raise RuntimeError(
                            f"Flutter launcher exited before becoming ready (code {process.returncode})."
                        )

                    window_found = bool(_window_ids())
                    candidate_port = _find_backend_port(
                        backend, expected_parent_pid=process.pid
                    )
                    backend_process_found = candidate_port is not None
                    if candidate_port is not None:
                        # Remember the port immediately, even before health is
                        # ready, so timeout/failure cleanup can still verify it.
                        port = candidate_port
                        backend_health_ready = _health_ready(
                            f"http://127.0.0.1:{candidate_port}/api/runtime/health"
                        )
                    else:
                        backend_health_ready = False

                    if window_found and port is not None and backend_health_ready:
                        break
                    time.sleep(0.25)
                else:
                    logs = _read_backend_logs(home)
                    try:
                        visible_windows = _visible_window_details()
                    except Exception as diagnostic_error:
                        visible_windows = [
                            f"Could not inspect visible X11 windows: {diagnostic_error}"
                        ]
                    window_details = "\n".join(visible_windows) or "(none detected)"
                    raise RuntimeError(
                        "Packaged Flutter window and backend did not become ready within 50 seconds.\n"
                        f"Expected window title: {WINDOW_TITLE}\n"
                        f"Matching window found: {window_found}\n"
                        f"Backend process found: {backend_process_found}\n"
                        f"Backend health ready: {backend_health_ready}\n"
                        f"Visible X11 windows:\n{window_details}\n"
                        f"Backend log:\n{logs[-6000:]}"
                    )

                # The first-launch screen performs several sequential local
                # status requests after the backend health endpoint is ready.
                # Let those requests complete before exercising the shutdown path.
                time.sleep(2)

                windows = _window_ids()
                if not windows:
                    try:
                        visible_windows = _visible_window_details()
                    except Exception as diagnostic_error:
                        visible_windows = [
                            f"Could not inspect visible X11 windows: {diagnostic_error}"
                        ]
                    raise RuntimeError(
                        "Flutter window disappeared before the close test.\n"
                        "Visible X11 windows:\n"
                        + ("\n".join(visible_windows) or "(none detected)")
                    )
                _request_window_close(int(windows[0]))

                try:
                    process.wait(timeout=15)
                except subprocess.TimeoutExpired as exc:
                    raise RuntimeError(
                        "Flutter did not exit after its window received a close event."
                    ) from exc
                if process.returncode != 0:
                    raise RuntimeError(
                        f"Flutter exited with unexpected code {process.returncode} after window close."
                    )

            assert port is not None
            shutdown_deadline = time.monotonic() + 10
            while time.monotonic() < shutdown_deadline and _port_is_open(port):
                time.sleep(0.25)
            if _port_is_open(port):
                raise RuntimeError(
                    f"The desktop backend still listens on port {port} after the Flutter window closed."
                )

        finally:
            if process is not None and process.poll() is None:
                # Terminate the owning UI process only. Its child backend's
                # parent watcher must perform the same cleanup as a real exit.
                process.terminate()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=3)
            if port is not None:
                cleanup_deadline = time.monotonic() + 8
                while time.monotonic() < cleanup_deadline and _port_is_open(port):
                    time.sleep(0.25)
                if _port_is_open(port):
                    print(
                        f"[smoke-test cleanup] Backend port {port} remained open after "
                        "the Flutter process was terminated.",
                        file=sys.stderr,
                    )
                else:
                    print(
                        f"[smoke-test cleanup] Backend port {port} was released.",
                        file=sys.stderr,
                    )

            output_text = ui_output.read_text(encoding="utf-8", errors="replace") if ui_output.exists() else ""
            logs = _read_backend_logs(home)
            if process is None or process.returncode != 0:
                if output_text.strip():
                    print("Flutter launcher output:\n" + output_text[-6000:], file=sys.stderr)
                if logs.strip():
                    print("Backend log:\n" + logs[-6000:], file=sys.stderr)

    print("Linux desktop smoke test passed:")
    print("- Flutter shared-library dependencies resolved")
    print("- Packaged Flutter window created under Xvfb")
    print("- Bundled backend started and returned HTTP 200 health")
    print("- Window close exited Flutter cleanly")
    print("- Desktop backend stopped and released its loopback port")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
