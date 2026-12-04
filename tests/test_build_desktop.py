from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from scripts import build_desktop


def _launcher(tmp_path: Path) -> Path:
    executable = tmp_path / "app.app" / "Contents" / "MacOS" / "ai_research_assistant"
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"test executable")
    return executable


def _lipo_info(monkeypatch: pytest.MonkeyPatch, output: str, commands: list[list[str]]) -> None:
    def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, stdout=output, stderr="")

    monkeypatch.setattr(build_desktop.subprocess, "run", fake_run)


def test_already_thin_macos_launcher_skips_thinning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    executable = _launcher(tmp_path)
    subprocess_commands: list[list[str]] = []
    run_commands: list[list[str]] = []
    _lipo_info(monkeypatch, f"Non-fat file: {executable} is architecture: arm64", subprocess_commands)
    monkeypatch.setattr(build_desktop, "run", lambda command, cwd: run_commands.append(command))

    result = build_desktop.thin_macos_runner(tmp_path / "app.app", "arm64")

    assert result == executable
    assert [command[1] for command in subprocess_commands] == ["-info"]
    assert run_commands == [["lipo", str(executable), "-verify_arch", "arm64"]]
    assert not executable.with_name(executable.name + ".thin").exists()


def test_universal_macos_launcher_is_thinned_to_requested_slice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    executable = _launcher(tmp_path)
    subprocess_commands: list[list[str]] = []
    run_commands: list[list[str]] = []
    _lipo_info(
        monkeypatch,
        f"Architectures in the fat file: {executable} are: x86_64 arm64",
        subprocess_commands,
    )
    def fake_run(command: list[str], cwd: Path) -> None:
        run_commands.append(command)
        if command[:2] == ["lipo", "-thin"]:
            Path(command[4]).write_bytes(b"arm64 slice")

    monkeypatch.setattr(build_desktop, "run", fake_run)

    result = build_desktop.thin_macos_runner(tmp_path / "app.app", "arm64")

    assert result == executable
    assert executable.read_bytes() == b"arm64 slice"
    assert run_commands[0][:3] == ["lipo", "-thin", "arm64"]
    assert run_commands[1] == ["lipo", str(executable), "-verify_arch", "arm64"]


def test_macos_launcher_missing_requested_slice_fails_clearly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    executable = _launcher(tmp_path)
    subprocess_commands: list[list[str]] = []
    run_commands: list[list[str]] = []
    _lipo_info(monkeypatch, f"Non-fat file: {executable} is architecture: x86_64", subprocess_commands)
    monkeypatch.setattr(build_desktop, "run", lambda command, cwd: run_commands.append(command))

    with pytest.raises(RuntimeError, match="does not contain the requested arm64 slice"):
        build_desktop.thin_macos_runner(tmp_path / "app.app", "arm64")

    assert run_commands == []
    assert len(subprocess_commands) == 1


def test_macos_lipo_output_must_be_recognized(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    executable = _launcher(tmp_path)
    subprocess_commands: list[list[str]] = []
    _lipo_info(monkeypatch, "unexpected lipo output", subprocess_commands)

    with pytest.raises(RuntimeError, match="Could not determine macOS launcher architectures"):
        build_desktop.thin_macos_runner(tmp_path / "app.app", "arm64")


def test_macos_notarization_rejects_adhoc_signing_before_build() -> None:
    with pytest.raises(RuntimeError, match="requires a Developer ID signing identity"):
        build_desktop.validate_macos_signing_options("-", "ara-notary")


def test_macos_local_adhoc_signing_does_not_require_notary_profile() -> None:
    build_desktop.validate_macos_signing_options("-", "")


def test_macos_developer_id_codesign_enables_hardened_runtime_and_timestamp(
    tmp_path: Path,
) -> None:
    command = build_desktop.macos_codesign_command(
        tmp_path / "app.app", "Developer ID Application: Example", tmp_path / "Release.entitlements"
    )
    assert command[:5] == ["codesign", "--force", "--deep", "--sign", "Developer ID Application: Example"]
    assert "--options" in command
    assert command[command.index("--options") + 1] == "runtime"
    assert "--timestamp" in command
    assert command[-1] == str(tmp_path / "app.app")


def test_macos_signature_verification_runs_after_signing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    commands: list[list[str]] = []
    monkeypatch.setattr(build_desktop, "run", lambda command, cwd: commands.append(command))
    app_bundle = tmp_path / "app.app"

    build_desktop.sign_macos_app(app_bundle, "-", tmp_path / "Release.entitlements")

    assert commands[0][0] == "codesign"
    assert commands[0][-1] == str(app_bundle)
    assert commands[1] == [
        "codesign", "--verify", "--deep", "--strict", "--verbose=2", str(app_bundle)
    ]


def test_macos_notarization_staples_validates_and_assesses_gatekeeper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    commands: list[list[str]] = []
    monkeypatch.setattr(build_desktop, "run", lambda command, cwd: commands.append(command))
    archive = tmp_path / "release.zip"
    app_bundle = tmp_path / "app.app"

    build_desktop.notarize_macos_app(archive, app_bundle, "ara-notary")

    assert commands[0] == [
        "xcrun", "notarytool", "submit", str(archive),
        "--keychain-profile", "ara-notary", "--wait"
    ]
    assert commands[1] == ["xcrun", "stapler", "staple", str(app_bundle)]
    assert commands[2] == ["xcrun", "stapler", "validate", str(app_bundle)]
    assert commands[3] == [
        "spctl", "--assess", "--type", "execute", "--verbose=2", str(app_bundle)
    ]


def test_debug_entitlements_have_no_duplicate_keys() -> None:
    import re
    import plistlib

    path = Path(build_desktop.FLUTTER_ROOT) / "macos/Runner/DebugProfile.entitlements"
    contents = path.read_text(encoding="utf-8")
    keys = re.findall(r"<key>(.*?)</key>", contents)
    assert len(keys) == len(set(keys))
    entitlements = plistlib.loads(contents.encode("utf-8"))
    assert entitlements["com.apple.security.network.client"] is True
    assert entitlements["com.apple.security.network.server"] is True


def test_linux_smoke_test_runs_dbus_session_inside_xvfb(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = {
        "dbus-run-session": "/usr/bin/dbus-run-session",
        "xvfb-run": "/usr/bin/xvfb-run",
    }
    monkeypatch.setattr(build_desktop.shutil, "which", lambda name: paths.get(name))

    app_bundle = tmp_path / "bundle"
    command = build_desktop.linux_smoke_test_command(app_bundle)

    assert command[:5] == [
        "/usr/bin/xvfb-run",
        "-a",
        "/usr/bin/dbus-run-session",
        "--",
        sys.executable,
    ]
    assert command[-2:] == [
        str(build_desktop.ROOT / "scripts" / "smoke_test_linux_desktop.py"),
        str(app_bundle),
    ]


def test_linux_smoke_test_requires_dbus_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        build_desktop.shutil, "which",
        lambda name: "/usr/bin/xvfb-run" if name == "xvfb-run" else None,
    )

    with pytest.raises(RuntimeError, match="requires dbus-run-session"):
        build_desktop.linux_smoke_test_command(tmp_path / "bundle")


def test_linux_smoke_test_requires_xvfb(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        build_desktop.shutil, "which",
        lambda name: "/usr/bin/dbus-run-session" if name == "dbus-run-session" else None,
    )

    with pytest.raises(RuntimeError, match="requires xvfb-run"):
        build_desktop.linux_smoke_test_command(tmp_path / "bundle")
