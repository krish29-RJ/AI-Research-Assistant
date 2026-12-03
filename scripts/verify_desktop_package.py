#!/usr/bin/env python3
"""Verify the final desktop archive and write a SHA-256 release manifest."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import posixpath
import stat
import struct
import tarfile
import zipfile
from pathlib import Path, PurePosixPath

PYTHON_VERSION = "3.13.18"
PYINSTALLER_VERSION = "6.22.3"
PLATFORM_IDS = {"macos": "darwin", "windows": "win32", "linux": "linux"}
ARCH_IDS = {"amd64": "x86_64", "x86_64": "x86_64", "arm64": "arm64", "aarch64": "aarch64"}


def _safe_archive_name(name: str) -> str:
    normalized = name.replace("\\", "/")
    path = PurePosixPath(normalized)
    if (
        not normalized
        or normalized.startswith("/")
        or path.is_absolute()
        or (path.parts and path.parts[0].endswith(":"))
        or ".." in path.parts
        or "\x00" in normalized
    ):
        raise ValueError(f"Unsafe archive member path: {name!r}")
    return str(path)


def _safe_link_target(member_name: str, target: str, archive_root: str) -> None:
    target_path = PurePosixPath(target)
    if not target or target_path.is_absolute() or target.startswith("\\"):
        raise ValueError(f"Unsafe absolute/empty link target in {member_name}: {target!r}")
    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(member_name), target))
    if resolved == ".." or resolved.startswith("../") or resolved.split("/", 1)[0] != archive_root:
        raise ValueError(f"Archive link escapes its application folder: {member_name} -> {target}")


def _expected_paths(platform_name: str, archive_root: str) -> dict[str, str]:
    if platform_name == "macos":
        prefix = f"{archive_root}/Contents/Resources/backend"
        return {
            "app": f"{archive_root}/Contents/MacOS/ai_research_assistant",
            "backend": f"{prefix}/ai-research-backend",
            "python": f"{prefix}/python/bin/python3",
            "build_info": f"{prefix}/BUILD_INFO.json",
        }
    if platform_name == "windows":
        prefix = f"{archive_root}/backend"
        return {
            "app": f"{archive_root}/ai_research_assistant.exe",
            "backend": f"{prefix}/ai-research-backend.exe",
            "python": f"{prefix}/python/python.exe",
            "build_info": f"{prefix}/BUILD_INFO.json",
        }
    prefix = f"{archive_root}/backend"
    return {
        "app": f"{archive_root}/ai_research_assistant",
        "backend": f"{prefix}/ai-research-backend",
        "python": f"{prefix}/python/bin/python3",
        "build_info": f"{prefix}/BUILD_INFO.json",
        "icon": f"{archive_root}/app_icon.png",
    }


def _read_zip(artifact: Path) -> tuple[set[str], dict[str, int], set[str], bytes]:
    names: set[str] = set()
    modes: dict[str, int] = {}
    regular_files: set[str] = set()
    build_info: bytes | None = None
    with zipfile.ZipFile(artifact) as archive:
        for member in archive.infolist():
            name = _safe_archive_name(member.filename)
            if name in names:
                raise ValueError(f"Duplicate archive member: {name}")
            names.add(name)
            mode = member.external_attr >> 16
            modes[name] = mode
            if member.is_dir():
                continue
            if stat.S_ISLNK(mode):
                target = archive.read(member).decode("utf-8", errors="strict")
                _safe_link_target(name, target, name.split("/", 1)[0])
            else:
                file_type = stat.S_IFMT(mode)
                if file_type not in (0, stat.S_IFREG):
                    raise ValueError(f"Unsupported special file in archive: {name}")
                regular_files.add(name)
        info_names = [name for name in names if name.endswith("/BUILD_INFO.json")]
        if len(info_names) != 1:
            raise ValueError("Archive must contain exactly one backend BUILD_INFO.json")
        if stat.S_ISLNK(modes.get(info_names[0], 0)):
            raise ValueError("Backend BUILD_INFO.json must be a regular file")
        return names, modes, regular_files, archive.read(info_names[0])


def _read_tar(artifact: Path) -> tuple[set[str], dict[str, int], set[str], bytes]:
    names: set[str] = set()
    modes: dict[str, int] = {}
    regular_files: set[str] = set()
    build_info: bytes | None = None
    with tarfile.open(artifact, "r:gz") as archive:
        for member in archive.getmembers():
            name = _safe_archive_name(member.name)
            if name in names:
                raise ValueError(f"Duplicate archive member: {name}")
            names.add(name)
            modes[name] = member.mode
            if member.issym():
                _safe_link_target(name, member.linkname, name.split("/", 1)[0])
            elif member.islnk():
                link = _safe_archive_name(member.linkname)
                if link.split("/", 1)[0] != name.split("/", 1)[0]:
                    raise ValueError(f"Hard link escapes its application folder: {name} -> {link}")
            elif member.isfile():
                regular_files.add(name)
            elif not member.isdir():
                raise ValueError(f"Unsupported special file in archive: {name}")
        info_names = [name for name in names if name.endswith("/BUILD_INFO.json")]
        if len(info_names) != 1:
            raise ValueError("Archive must contain exactly one backend BUILD_INFO.json")
        info_member = archive.getmember(info_names[0])
        stream = archive.extractfile(info_member)
        if stream is None:
            raise ValueError("Could not read backend BUILD_INFO.json")
        build_info = stream.read()
        if info_names[0] not in regular_files:
            raise ValueError("Backend BUILD_INFO.json must be a regular file")
    return names, modes, regular_files, build_info


def _verify_macos_runner_architecture(artifact: Path, runner_path: str, architecture: str) -> None:
    expected_cpu_types = {"x86_64": 0x01000007, "arm64": 0x0100000C}
    normalized = ARCH_IDS.get(architecture.lower(), architecture.lower())
    expected = expected_cpu_types.get(normalized)
    if expected is None:
        raise ValueError(f"Unsupported macOS launcher architecture: {architecture}")
    with zipfile.ZipFile(artifact) as archive:
        payload = archive.read(runner_path)
    if len(payload) < 32:
        raise ValueError("macOS launcher is too small to contain a 64-bit Mach-O header")
    magic = struct.unpack_from("<I", payload, 0)[0]
    if magic != 0xFEEDFACF:
        raise ValueError("macOS launcher must be a thin 64-bit Mach-O binary; universal/other formats are not accepted")
    actual = struct.unpack_from("<I", payload, 4)[0]
    if actual != expected:
        actual_name = {0x01000007: "x86_64", 0x0100000C: "arm64"}.get(actual, hex(actual))
        raise ValueError(f"macOS launcher architecture mismatch: expected {normalized}, got {actual_name}")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_package(
    artifact: Path,
    *,
    platform_name: str,
    architecture: str,
    write_manifest: bool = True,
) -> dict[str, object]:
    artifact = artifact.expanduser().resolve()
    if not artifact.is_file() or artifact.stat().st_size == 0:
        raise ValueError(f"Desktop archive does not exist or is empty: {artifact}")
    if platform_name not in PLATFORM_IDS:
        raise ValueError(f"Unsupported platform: {platform_name}")

    if zipfile.is_zipfile(artifact):
        names, modes, regular_files, build_info_bytes = _read_zip(artifact)
    elif tarfile.is_tarfile(artifact):
        names, modes, regular_files, build_info_bytes = _read_tar(artifact)
    else:
        raise ValueError("Desktop package must be a ZIP or gzip-compressed TAR archive")

    if platform_name == "macos":
        root = "ai_research_assistant.app"
    elif platform_name == "windows":
        root = f"AI-Research-Assistant-{platform_name}-{architecture}"
    else:
        root = "bundle"

    required = _expected_paths(platform_name, root)
    missing = [path for path in required.values() if path not in regular_files]
    if missing:
        raise ValueError("Desktop archive is missing required files: " + ", ".join(missing))

    if platform_name == "macos":
        _verify_macos_runner_architecture(artifact, required["app"], architecture)

    if platform_name != "windows":
        for label in ("app", "backend", "python"):
            mode = modes.get(required[label], 0)
            if not mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH):
                raise ValueError(f"Required executable is missing execute permission: {required[label]}")

    build_info = json.loads(build_info_bytes.decode("utf-8"))
    expected_target = f"{PLATFORM_IDS[platform_name]}-{ARCH_IDS.get(architecture.lower(), architecture.lower())}"
    if build_info.get("target") != expected_target:
        raise ValueError(f"Backend target mismatch: expected {expected_target}, got {build_info.get('target')!r}")
    if build_info.get("python_runtime") != PYTHON_VERSION:
        raise ValueError(f"Unexpected bundled Python version: {build_info.get('python_runtime')!r}")
    if build_info.get("pyinstaller") != PYINSTALLER_VERSION or build_info.get("frozen_backend") is not True:
        raise ValueError("Backend BUILD_INFO.json does not match the pinned frozen build configuration")

    digest = sha256_file(artifact)
    manifest: dict[str, object] = {
        "schema_version": 1,
        "artifact": artifact.name,
        "platform": platform_name,
        "architecture": architecture,
        "size_bytes": artifact.stat().st_size,
        "sha256": digest,
        "backend_target": expected_target,
        "python_runtime": PYTHON_VERSION,
        "pyinstaller": PYINSTALLER_VERSION,
        "verified": True,
    }
    if write_manifest:
        manifest_path = artifact.with_name(artifact.name + ".manifest.json")
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        manifest["manifest_path"] = str(manifest_path)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    parser.add_argument("--platform", required=True, choices=tuple(PLATFORM_IDS))
    parser.add_argument("--architecture", required=True)
    args = parser.parse_args()
    result = verify_package(args.artifact, platform_name=args.platform, architecture=args.architecture)
    print(json.dumps(result, indent=2))
    print("Desktop release archive verification passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
