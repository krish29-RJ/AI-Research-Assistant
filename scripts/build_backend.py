#!/usr/bin/env python3
"""Build the frozen API sidecar and bundle a verified standalone Python runtime.

Run this script on the target operating system. PyInstaller does not cross-build
binaries for other operating systems.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import ssl
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

import certifi

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
MANIFEST = ROOT / "packaging" / "python-runtime.json"
SPEC = ROOT / "packaging" / "backend.spec"
MAX_RUNTIME_ARCHIVE_BYTES = 100 * 1024 * 1024


def native_target() -> str:
    machine = platform.machine().lower()
    arch = {
        "arm64": "arm64",
        "aarch64": "arm64" if sys.platform == "darwin" else "aarch64",
        "x86_64": "x86_64",
        "amd64": "x86_64",
    }.get(machine)
    if sys.platform == "darwin":
        os_name = "darwin"
    elif sys.platform == "win32":
        os_name = "win32"
    elif sys.platform.startswith("linux"):
        os_name = "linux"
    else:
        raise RuntimeError(f"Unsupported build operating system: {sys.platform}")
    if not arch:
        raise RuntimeError(f"Unsupported build architecture: {machine}")
    return f"{os_name}-{arch}"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def download_runtime(asset: str, expected_sha256: str, destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_file() and sha256_file(destination) == expected_sha256:
        return destination
    temporary = destination.with_suffix(destination.suffix + ".part")
    temporary.unlink(missing_ok=True)
    url = (
        "https://github.com/astral-sh/python-build-standalone/releases/download/"
        f"{json.loads(MANIFEST.read_text(encoding='utf-8'))['release']}/{asset}"
    )
    request = urllib.request.Request(url, headers={"User-Agent": "AI-Research-Assistant-Desktop-Build/1.0"})
    downloaded = 0
    try:
        tls_context = ssl.create_default_context(cafile=certifi.where())
        with urllib.request.urlopen(request, timeout=45, context=tls_context) as response, temporary.open("wb") as output:
            length = response.headers.get("Content-Length")
            if length and int(length) > MAX_RUNTIME_ARCHIVE_BYTES:
                raise RuntimeError("The standalone Python archive exceeds the 100 MB limit.")
            while True:
                block = response.read(256 * 1024)
                if not block:
                    break
                downloaded += len(block)
                if downloaded > MAX_RUNTIME_ARCHIVE_BYTES:
                    raise RuntimeError("The standalone Python archive exceeded the 100 MB limit.")
                output.write(block)
        actual = sha256_file(temporary)
        if actual != expected_sha256:
            raise RuntimeError(f"Standalone Python checksum mismatch: expected {expected_sha256}, received {actual}.")
        temporary.replace(destination)
        return destination
    finally:
        temporary.unlink(missing_ok=True)


def extract_runtime(archive_path: Path, output_directory: Path) -> Path:
    """Safely extract the standalone Python archive, materializing in-tree links."""
    from core.searxng_runtime.manager import SearXNGRuntimeManager

    output_directory.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive_path, "r:gz") as archive:
        SearXNGRuntimeManager._safe_extract(archive, output_directory)
    python_root = output_directory / "python"
    if not python_root.is_dir():
        raise RuntimeError("The standalone Python archive did not contain its expected 'python/' folder.")
    return python_root


def run(command: list[str], *, cwd: Path = ROOT) -> None:
    print("+", " ".join(str(part) for part in command), flush=True)
    subprocess.run(command, cwd=cwd, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "packaged-backend")
    parser.add_argument("--cache", type=Path, default=ROOT / "dist" / "build-cache")
    parser.add_argument("--skip-python-runtime", action="store_true", help="Only for local PyInstaller debugging; not a distributable bundle.")
    parser.add_argument("--clean", action="store_true", help="Remove only the selected output and cache folders before building.")
    args = parser.parse_args()

    target = native_target()
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    runtime_config = manifest["architectures"].get(target)
    if not runtime_config and not args.skip_python_runtime:
        raise RuntimeError(f"No standalone Python build is pinned for {target}.")

    output = args.output.expanduser().resolve()
    cache = args.cache.expanduser().resolve()
    if args.clean:
        for folder in (output, cache):
            if folder.exists():
                shutil.rmtree(folder)
    output.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)

    if not (ROOT / ".venv").exists():
        print("Note: building with the active Python environment. Install project runtime and build dependencies first.")

    pyinstaller_output = cache / "pyinstaller-dist"
    pyinstaller_work = cache / "pyinstaller-work"
    run([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
        "--distpath", str(pyinstaller_output), "--workpath", str(pyinstaller_work),
        str(SPEC),
    ])

    source_bundle = pyinstaller_output / "ai-research-backend"
    if not source_bundle.is_dir():
        raise RuntimeError(f"PyInstaller did not create the expected folder: {source_bundle}")
    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)
    backend_destination = output / "backend"
    shutil.copytree(source_bundle, backend_destination)

    if not args.skip_python_runtime:
        asset = runtime_config["asset"]
        archive = download_runtime(
            asset,
            runtime_config["sha256"],
            cache / asset,
        )
        extraction = cache / f"python-runtime-{target}"
        if extraction.exists():
            shutil.rmtree(extraction)
        python_root = extract_runtime(archive, extraction)
        bundled_python = backend_destination / "python"
        shutil.copytree(python_root, bundled_python)
        python_executable = bundled_python / runtime_config["executable"]
        if not python_executable.is_file():
            raise RuntimeError(f"The bundled bootstrap Python executable is missing: {python_executable}")
        run([str(python_executable), "--version"], cwd=backend_destination)
        run([str(python_executable), "-m", "pip", "--version"], cwd=backend_destination)

    binary_name = "ai-research-backend.exe" if sys.platform == "win32" else "ai-research-backend"
    backend_executable = backend_destination / binary_name
    if not backend_executable.is_file():
        raise RuntimeError(f"The backend sidecar executable is missing: {backend_executable}")
    (backend_destination / "BUILD_INFO.json").write_text(json.dumps({
        "target": target,
        "python_runtime": manifest["python_version"] if not args.skip_python_runtime else None,
        "python_runtime_release": manifest["release"] if not args.skip_python_runtime else None,
        "pyinstaller": "6.22.3",
        "frozen_backend": True,
    }, indent=2) + "\n", encoding="utf-8")
    print(f"Backend bundle staged at: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
