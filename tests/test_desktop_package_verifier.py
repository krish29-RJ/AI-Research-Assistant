from __future__ import annotations

import io
import json
import stat
import struct
import tarfile
import zipfile
from pathlib import Path

import pytest

from scripts.verify_desktop_package import verify_package


def _layout(platform_name: str, architecture: str) -> dict[str, str]:
    root = (
        "ai_research_assistant.app"
        if platform_name == "macos"
        else f"AI-Research-Assistant-{platform_name}-{architecture}"
        if platform_name == "windows"
        else "bundle"
    )
    if platform_name == "macos":
        base = f"{root}/Contents/Resources/backend"
        return {
            "app": f"{root}/Contents/MacOS/ai_research_assistant",
            "backend": f"{base}/ai-research-backend",
            "python": f"{base}/python/bin/python3",
            "build_info": f"{base}/BUILD_INFO.json",
        }
    if platform_name == "windows":
        base = f"{root}/backend"
        return {
            "app": f"{root}/ai_research_assistant.exe",
            "backend": f"{base}/ai-research-backend.exe",
            "python": f"{base}/python/python.exe",
            "build_info": f"{base}/BUILD_INFO.json",
        }
    base = f"{root}/backend"
    return {
        "app": f"{root}/ai_research_assistant",
        "backend": f"{base}/ai-research-backend",
        "python": f"{base}/python/bin/python3",
        "build_info": f"{base}/BUILD_INFO.json",
        "icon": f"{root}/app_icon.png",
    }


def _executable_bytes(platform_name: str, architecture: str, label: str) -> bytes:
    if platform_name == "macos" and label == "app":
        cpu_type = {"arm64": 0x0100000C, "x86_64": 0x01000007}[architecture]
        return struct.pack("<II", 0xFEEDFACF, cpu_type) + bytes(24)
    return b"executable"


def _build_info(platform_name: str, architecture: str) -> bytes:
    os_id = {"macos": "darwin", "windows": "win32", "linux": "linux"}[platform_name]
    arch_id = {"amd64": "x86_64", "x86_64": "x86_64", "arm64": "arm64"}[architecture]
    return json.dumps({
        "target": f"{os_id}-{arch_id}",
        "python_runtime": "3.13.18",
        "pyinstaller": "6.22.3",
        "frozen_backend": True,
    }).encode()


def _make_zip(path: Path, platform_name: str, architecture: str, *, executable_mode: int = 0o755) -> Path:
    layout = _layout(platform_name, architecture)
    with zipfile.ZipFile(path, "w") as archive:
        for label in ("app", "backend", "python"):
            info = zipfile.ZipInfo(layout[label])
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | executable_mode) << 16
            archive.writestr(info, _executable_bytes(platform_name, architecture, label))
        archive.writestr(layout["build_info"], _build_info(platform_name, architecture))
    return path


def _make_tar(
    path: Path, platform_name: str, architecture: str, *, symlink_escape: bool = False
) -> Path:
    layout = _layout(platform_name, architecture)
    with tarfile.open(path, "w:gz") as archive:
        for label in ("app", "backend", "python"):
            info = tarfile.TarInfo(layout[label])
            info.size = len(b"executable")
            info.mode = 0o755
            archive.addfile(info, io.BytesIO(b"executable"))
        payload = _build_info(platform_name, architecture)
        info = tarfile.TarInfo(layout["build_info"])
        info.size = len(payload)
        info.mode = 0o644
        archive.addfile(info, io.BytesIO(payload))
        if platform_name == "linux":
            icon_payload = (
                Path(__file__).resolve().parents[1] / "packaging/icons/ai_research_assistant.png"
            ).read_bytes()
            icon_info = tarfile.TarInfo(layout["icon"])
            icon_info.size = len(icon_payload)
            icon_info.mode = 0o644
            archive.addfile(icon_info, io.BytesIO(icon_payload))
        if symlink_escape:
            link = tarfile.TarInfo("bundle/lib/escape")
            link.type = tarfile.SYMTYPE
            link.linkname = "../../../../etc/passwd"
            archive.addfile(link)
    return path


@pytest.mark.parametrize(
    ("platform_name", "architecture", "suffix"),
    [("macos", "arm64", ".zip"), ("windows", "amd64", ".zip"), ("linux", "x86_64", ".tar.gz")],
)
def test_verifies_platform_archives_and_writes_manifest(
    tmp_path: Path, platform_name: str, architecture: str, suffix: str
) -> None:
    artifact = tmp_path / f"AI-Research-Assistant-{platform_name}-{architecture}{suffix}"
    if platform_name == "linux":
        _make_tar(artifact, platform_name, architecture)
    else:
        _make_zip(artifact, platform_name, architecture)

    result = verify_package(artifact, platform_name=platform_name, architecture=architecture)

    assert result["verified"] is True
    assert result["backend_target"] in {"darwin-arm64", "win32-x86_64", "linux-x86_64"}
    manifest = artifact.with_name(artifact.name + ".manifest.json")
    assert manifest.is_file()
    assert json.loads(manifest.read_text())["sha256"] == result["sha256"]


def test_rejects_archive_path_traversal(tmp_path: Path) -> None:
    artifact = _make_zip(tmp_path / "macos.zip", "macos", "arm64")
    with zipfile.ZipFile(artifact, "a") as archive:
        archive.writestr("../../outside.txt", b"unsafe")

    with pytest.raises(ValueError, match="Unsafe archive member path"):
        verify_package(artifact, platform_name="macos", architecture="arm64", write_manifest=False)


def test_rejects_missing_execute_permission(tmp_path: Path) -> None:
    artifact = _make_zip(tmp_path / "macos.zip", "macos", "arm64", executable_mode=0o644)

    with pytest.raises(ValueError, match="execute permission"):
        verify_package(artifact, platform_name="macos", architecture="arm64", write_manifest=False)


def test_rejects_backend_target_mismatch(tmp_path: Path) -> None:
    artifact = tmp_path / "macos.zip"
    layout = _layout("macos", "arm64")
    with zipfile.ZipFile(artifact, "w") as archive:
        for label in ("app", "backend", "python"):
            info = zipfile.ZipInfo(layout[label])
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o755) << 16
            archive.writestr(info, _executable_bytes("macos", "arm64", label))
        archive.writestr(layout["build_info"], _build_info("macos", "x86_64"))

    with pytest.raises(ValueError, match="Backend target mismatch"):
        verify_package(artifact, platform_name="macos", architecture="arm64", write_manifest=False)


def test_rejects_tar_symlink_escape(tmp_path: Path) -> None:
    artifact = _make_tar(
        tmp_path / "linux.tar.gz", "linux", "x86_64", symlink_escape=True
    )

    with pytest.raises(ValueError, match="escapes its application folder"):
        verify_package(artifact, platform_name="linux", architecture="x86_64", write_manifest=False)


def test_rejects_directory_in_place_of_executable(tmp_path: Path) -> None:
    artifact = tmp_path / "macos.zip"
    layout = _layout("macos", "arm64")
    with zipfile.ZipFile(artifact, "w") as archive:
        archive.writestr(layout["app"] + "/", b"")
        for label in ("backend", "python"):
            info = zipfile.ZipInfo(layout[label])
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o755) << 16
            archive.writestr(info, b"executable")
        archive.writestr(layout["build_info"], _build_info("macos", "arm64"))

    with pytest.raises(ValueError, match="missing required files"):
        verify_package(artifact, platform_name="macos", architecture="arm64", write_manifest=False)


def test_rejects_macos_launcher_with_wrong_cpu_slice(tmp_path: Path) -> None:
    artifact = tmp_path / "macos.zip"
    layout = _layout("macos", "arm64")
    with zipfile.ZipFile(artifact, "w") as archive:
        for label in ("app", "backend", "python"):
            info = zipfile.ZipInfo(layout[label])
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o755) << 16
            launcher_arch = "x86_64" if label == "app" else "arm64"
            archive.writestr(info, _executable_bytes("macos", launcher_arch, label))
        archive.writestr(layout["build_info"], _build_info("macos", "arm64"))

    with pytest.raises(ValueError, match="launcher architecture mismatch"):
        verify_package(artifact, platform_name="macos", architecture="arm64", write_manifest=False)
