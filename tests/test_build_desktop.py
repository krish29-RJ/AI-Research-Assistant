from __future__ import annotations

import subprocess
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
    assert run_commands == [["lipo", "-verify_arch", "arm64", str(executable)]]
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
    assert run_commands[1] == ["lipo", "-verify_arch", "arm64", str(executable)]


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
