from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import smoke_test_linux_desktop


def test_flutter_shared_library_check_passes_when_dependencies_resolve(tmp_path, monkeypatch):
    bundle = tmp_path / "bundle"
    library = bundle / "lib" / "libflutter_linux_gtk.so"
    library.parent.mkdir(parents=True)
    library.write_bytes(b"test fixture")
    observed = {}

    def fake_run(command, **kwargs):
        observed["command"] = command
        observed["timeout"] = kwargs["timeout"]
        return SimpleNamespace(returncode=0, stdout="libGLESv2.so.2 => /lib/libGLESv2.so.2 (0x1234)\n", stderr="")

    monkeypatch.setattr(smoke_test_linux_desktop.ctypes, "CDLL", lambda _name: object())
    monkeypatch.setattr(smoke_test_linux_desktop.subprocess, "run", fake_run)

    smoke_test_linux_desktop.check_flutter_shared_libraries(bundle)

    assert observed["command"] == ["ldd", str(library)]
    assert observed["timeout"] == 20


def test_flutter_shared_library_check_names_missing_gles_dependency(tmp_path, monkeypatch):
    bundle = tmp_path / "bundle"
    library = bundle / "lib" / "libflutter_linux_gtk.so"
    library.parent.mkdir(parents=True)
    library.write_bytes(b"test fixture")
    monkeypatch.setattr(smoke_test_linux_desktop.ctypes, "CDLL", lambda _name: object())
    monkeypatch.setattr(
        smoke_test_linux_desktop.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(
            returncode=0,
            stdout="libGLESv2.so.2 => not found\nlibgtk-3.so.0 => /lib/libgtk-3.so.0\n",
            stderr="",
        ),
    )

    with pytest.raises(RuntimeError, match=r"libGLESv2\.so\.2 => not found"):
        smoke_test_linux_desktop.check_flutter_shared_libraries(bundle)


def test_flutter_shared_library_check_reports_missing_flutter_library(tmp_path, monkeypatch):
    monkeypatch.setattr(smoke_test_linux_desktop.ctypes, "CDLL", lambda _name: object())
    with pytest.raises(RuntimeError, match="Flutter Linux shared library is missing"):
        smoke_test_linux_desktop.check_flutter_shared_libraries(tmp_path)


def test_flutter_shared_library_check_names_missing_dynamic_gles_library(tmp_path, monkeypatch):
    monkeypatch.setattr(
        smoke_test_linux_desktop.ctypes,
        "CDLL",
        lambda _name: (_ for _ in ()).throw(OSError("shared object missing")),
    )
    with pytest.raises(RuntimeError, match="install the libgles2 system package"):
        smoke_test_linux_desktop.check_flutter_shared_libraries(tmp_path)


@pytest.mark.parametrize(
    "arguments,expected",
    [
        (["ai-research-backend", "--host", "127.0.0.1", "--port", "43127"], 43127),
        (["ai-research-backend", "--port", "0"], None),
        (["ai-research-backend", "--host", "127.0.0.1"], None),
    ],
)
def test_backend_port_is_parsed_from_the_actual_process_arguments(arguments, expected):
    assert smoke_test_linux_desktop._backend_port_from_arguments(arguments) == expected


def test_parent_pid_is_read_from_proc_status():
    status = "Name:\tai-research-backend\nState:\tS (sleeping)\nPPid:\t4321\n"
    assert smoke_test_linux_desktop._parent_pid_from_status(status) == 4321
    assert smoke_test_linux_desktop._parent_pid_from_status("Name:\tbackend\n") is None


def test_window_ids_searches_for_the_actual_gtk_window_title(monkeypatch):
    observed = {}

    def fake_run(command, **kwargs):
        observed["command"] = command
        observed["kwargs"] = kwargs
        return SimpleNamespace(returncode=0, stdout="12345\n", stderr="")

    monkeypatch.setattr(smoke_test_linux_desktop.subprocess, "run", fake_run)

    assert smoke_test_linux_desktop._window_ids() == ["12345"]
    assert observed["command"] == [
        "xdotool", "search", "--onlyvisible", "--name", "AI Research Assistant"
    ]
    assert observed["kwargs"]["timeout"] == 5


def test_window_ids_returns_empty_when_no_matching_window_exists(monkeypatch):
    monkeypatch.setattr(
        smoke_test_linux_desktop.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=1, stdout="", stderr=""),
    )

    assert smoke_test_linux_desktop._window_ids() == []


def test_visible_window_details_reports_title_class_and_pid(monkeypatch):
    commands = []

    def fake_run(command, **_kwargs):
        commands.append(command)
        if command == ["xdotool", "search", "--onlyvisible", "--name", ".*"]:
            return SimpleNamespace(returncode=0, stdout="12345\n", stderr="")
        values = {
            ("xdotool", "getwindowname", "12345"): "AI Research Assistant\n",
            ("xdotool", "getwindowclassname", "12345"): "io.github.krish29rj.ai_research_assistant\n",
            ("xdotool", "getwindowpid", "12345"): "4321\n",
        }
        value = values[tuple(command)]
        return SimpleNamespace(returncode=0, stdout=value, stderr="")

    monkeypatch.setattr(smoke_test_linux_desktop.subprocess, "run", fake_run)

    details = smoke_test_linux_desktop._visible_window_details()

    assert len(details) == 1
    assert "title='AI Research Assistant'" in details[0]
    assert "class='io.github.krish29rj.ai_research_assistant'" in details[0]
    assert "pid=4321" in details[0]
    assert commands[0] == ["xdotool", "search", "--onlyvisible", "--name", ".*"]


def test_visible_window_details_handles_no_visible_windows(monkeypatch):
    monkeypatch.setattr(
        smoke_test_linux_desktop.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=1, stdout="", stderr=""),
    )

    assert smoke_test_linux_desktop._visible_window_details() == []


def test_window_matcher_stays_aligned_with_native_gtk_title():
    runner_source = (
        Path(__file__).resolve().parents[1]
        / "flutter_ui"
        / "linux"
        / "runner"
        / "my_application.cc"
    ).read_text(encoding="utf-8")

    expected_gtk_title = (
        f'gtk_window_set_title(window, "{smoke_test_linux_desktop.WINDOW_TITLE}");'
    )
    assert expected_gtk_title in runner_source
