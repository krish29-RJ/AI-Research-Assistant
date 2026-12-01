"""Shared process-launch policy for the local desktop backend."""

from __future__ import annotations

import os
import socket
from pathlib import Path
from typing import Mapping

from .paths import get_data_dir

ALLOWED_LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}


def validate_loopback_host(host: str) -> str:
    """Reject non-loopback bind addresses so the backend cannot be exposed."""
    if host not in ALLOWED_LOOPBACK_HOSTS:
        raise ValueError("The desktop backend must bind to localhost only.")
    return host


def reserve_loopback_port(host: str = "127.0.0.1") -> int:
    """Ask the OS for an unused local port, then release the temporary socket."""
    validate_loopback_host(host)
    family = socket.AF_INET6 if host == "::1" else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as server:
        server.bind((host, 0))
        return int(server.getsockname()[1])


def backend_environment(
    port: int,
    *,
    base_environment: Mapping[str, str] | None = None,
    data_dir: str | Path | None = None,
) -> dict[str, str]:
    """Build a minimal environment for a local backend child process."""
    if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
        raise ValueError("Backend port must be between 1 and 65535.")
    env = dict(os.environ if base_environment is None else base_environment)
    env["AI_RESEARCH_ASSISTANT_DATA_DIR"] = str(
        Path(data_dir).expanduser().resolve() if data_dir is not None else get_data_dir()
    )
    env["AI_RESEARCH_BACKEND_PORT"] = str(port)
    env["AI_RESEARCH_BACKEND_HOST"] = "127.0.0.1"
    env["PYTHONUNBUFFERED"] = "1"
    return env
