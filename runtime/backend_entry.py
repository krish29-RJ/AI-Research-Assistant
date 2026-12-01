"""Start the AI Research Assistant backend as a local desktop child process."""

from __future__ import annotations

import argparse
import ctypes
import logging
import os
import sys
import threading

import uvicorn

from core.runtime.process_manager import validate_loopback_host
from core.runtime.paths import get_log_dir


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="AI Research Assistant local backend")
    parser.add_argument("--host", default=os.getenv("AI_RESEARCH_BACKEND_HOST", "127.0.0.1"))
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.getenv("AI_RESEARCH_BACKEND_PORT", "8000")),
    )
    return parser




def _parent_process_is_alive(parent_pid: int) -> bool:
    """Check whether the Flutter desktop process still exists.

    On macOS/Linux, a child is reparented when its original UI process exits.
    On Windows, wait on a process synchronization handle because the recorded
    parent PID does not change after its parent exits.
    """
    if parent_pid <= 1:
        return True
    if sys.platform == "win32":
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = ctypes.c_void_p
        kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        kernel32.WaitForSingleObject.restype = ctypes.c_uint32
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = kernel32.OpenProcess(0x00100000, False, parent_pid)  # SYNCHRONIZE
        if not handle:
            return False
        try:
            return kernel32.WaitForSingleObject(handle, 0) == 0x00000102  # WAIT_TIMEOUT
        finally:
            kernel32.CloseHandle(handle)
    return os.getppid() == parent_pid


def _watch_desktop_parent(
    server: uvicorn.Server,
    parent_pid: int,
    stop_event: threading.Event,
    *,
    is_alive=_parent_process_is_alive,
    interval: float = 0.75,
) -> None:
    """Ask Uvicorn to gracefully shut down when the owning UI process exits."""
    while not stop_event.wait(interval):
        try:
            alive = is_alive(parent_pid)
        except Exception:
            # A transient process-inspection failure must not kill a healthy
            # backend. A later poll can retry.
            logging.getLogger(__name__).exception("Could not inspect desktop parent process")
            continue
        if not alive:
            logging.getLogger(__name__).info(
                "Desktop parent process %s has exited; shutting down its local backend.",
                parent_pid,
            )
            server.should_exit = True
            return


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    host = validate_loopback_host(args.host)
    if not 1 <= args.port <= 65535:
        raise SystemExit("Backend port must be between 1 and 65535.")

    log_dir = get_log_dir()
    logging.basicConfig(
        filename=log_dir / "backend.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # The frozen Windows backend is a windowed executable. Keep diagnostics in
    # the app-data log file instead of depending on a console stream.
    logging.getLogger("uvicorn").setLevel(logging.INFO)
    logging.getLogger("uvicorn.error").propagate = True
    logging.getLogger("uvicorn.access").propagate = True
    config = uvicorn.Config(
        "api.server:app",
        host=host,
        port=args.port,
        log_level="info",
        access_log=False,
        server_header=False,
        date_header=False,
        log_config=None,
    )
    server = uvicorn.Server(config)
    try:
        parent_pid = int(os.getenv("AI_RESEARCH_DESKTOP_PARENT_PID", "0"))
    except ValueError:
        parent_pid = 0
    stop_parent_monitor = threading.Event()
    parent_monitor = None
    if parent_pid > 1:
        parent_monitor = threading.Thread(
            target=_watch_desktop_parent,
            args=(server, parent_pid, stop_parent_monitor),
            name="desktop-parent-watch",
            daemon=True,
        )
        parent_monitor.start()
    try:
        server.run()
    finally:
        stop_parent_monitor.set()
        if parent_monitor is not None:
            parent_monitor.join(timeout=1.5)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
