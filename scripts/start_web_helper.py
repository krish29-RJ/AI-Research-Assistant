#!/usr/bin/env python3
"""Start the loopback-only AI Research Assistant helper for the public web UI.

A fresh token is generated per run and delivered only to the exact approved website origin after a user-initiated pairing request.
"""

from __future__ import annotations

import argparse
import os
import re
import secrets
import sys
from pathlib import Path
from urllib.parse import urlsplit

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_EXTENSION_ID = "pbleffkoncocbpcdnnhgpfpicecpdpad"
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def validate_origin(value: str) -> str:
    """Accept one exact HTTPS site origin (or HTTP localhost for development)."""
    parsed = urlsplit(value.strip())
    try:
        port = parsed.port
    except ValueError as exc:
        raise argparse.ArgumentTypeError("The website origin contains an invalid port.") from exc
    if (
        parsed.scheme not in {"https", "http"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise argparse.ArgumentTypeError("Provide a site origin only, e.g. https://your-app.vercel.app")
    host = parsed.hostname.lower()
    if parsed.scheme == "http" and host not in {"localhost", "127.0.0.1", "::1"}:
        raise argparse.ArgumentTypeError("Non-local website origins must use HTTPS.")
    if parsed.scheme == "https" and host in {"localhost", "127.0.0.1", "::1"}:
        raise argparse.ArgumentTypeError("Use http:// for localhost development origins.")
    authority_host = f"[{host}]" if ":" in host else host
    include_port = port is not None and not (
        (parsed.scheme == "https" and port == 443)
        or (parsed.scheme == "http" and port == 80)
    )
    authority = f"{authority_host}:{port}" if include_port else authority_host
    return f"{parsed.scheme}://{authority}"


def validate_extension_id(value: str) -> str:
    """Accept a Chrome extension ID (32 characters in the a-p alphabet)."""
    normalized = value.strip().lower()
    if not re.fullmatch(r"[a-p]{32}", normalized):
        raise argparse.ArgumentTypeError("Provide a valid 32-character Chrome extension ID.")
    return normalized


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Start the local AI Research Assistant helper for the browser app."
    )
    parser.add_argument(
        "--origin",
        type=validate_origin,
        default=os.getenv("AI_RESEARCH_WEB_ORIGIN"),
        help="Exact website origin, e.g. https://your-app.vercel.app",
    )
    parser.add_argument(
        "--extension-id",
        type=validate_extension_id,
        default=os.getenv("AI_RESEARCH_EXTENSION_ID", DEFAULT_EXTENSION_ID),
        help="Trusted Chrome extension ID (defaults to the bundled connector).",
    )
    args = parser.parse_args()

    if not args.origin:
        parser.error("--origin is required (or set AI_RESEARCH_WEB_ORIGIN).")

    token = secrets.token_urlsafe(32)
    os.environ["AI_RESEARCH_LOCAL_AUTH_TOKEN"] = token
    os.environ["AI_RESEARCH_WEB_ORIGIN"] = args.origin
    os.environ["AI_RESEARCH_EXTENSION_ID"] = args.extension_id
    os.environ["CORS_ALLOW_ORIGINS"] = args.origin
    os.environ["AI_RESEARCH_BACKEND_HOST"] = "127.0.0.1"
    os.environ["AI_RESEARCH_BACKEND_PORT"] = "8000"

    print("\nAI Research Assistant — Local Web Helper", flush=True)
    print("Listening only on: http://127.0.0.1:8000", flush=True)
    print("Approved website: " + args.origin, flush=True)
    print("Website pairing origin: " + args.origin, flush=True)
    print("Direct website pairing is enabled; no browser extension or manual token copy is required.", flush=True)
    print("\nKeep this terminal open while researching. Closing it stops the helper.\n", flush=True)

    os.chdir(PROJECT_ROOT)
    sys.argv = ["backend_entry", "--host", "127.0.0.1", "--port", "8000"]
    from runtime.backend_entry import main as run_backend

    return run_backend()


if __name__ == "__main__":
    raise SystemExit(main())
