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


def test_process_matches_executable_uses_kernel_executable_path(tmp_path):
    backend = tmp_path / "backend" / "ai-research-backend"
    backend.parent.mkdir()
    backend.write_text("backend", encoding="utf-8")

    assert smoke_test_linux_desktop._process_matches_executable(
        backend, ["/different/argv0"], backend
    )


def test_process_matches_executable_falls_back_to_invoked_path_under_emulation(tmp_path):
    backend = tmp_path / "bundle" / "backend" / "ai-research-backend"
    backend.parent.mkdir(parents=True)
    backend.write_text("backend", encoding="utf-8")

    emulator = tmp_path / "rosetta"
    emulator.write_text("emulator", encoding="utf-8")
    proc_executable = tmp_path / "proc" / "1234" / "exe"
    proc_executable.parent.mkdir(parents=True)
    proc_executable.symlink_to(emulator)

    assert smoke_test_linux_desktop._process_matches_executable(
        proc_executable, [str(backend), "--port", "1234"], backend
    )


def test_process_matches_executable_rejects_unrelated_process(tmp_path):
    backend = tmp_path / "backend" / "ai-research-backend"
    backend.parent.mkdir()
    backend.write_text("backend", encoding="utf-8")

    unrelated = tmp_path / "unrelated"
    unrelated.write_text("unrelated", encoding="utf-8")
    proc_executable = tmp_path / "proc" / "1234" / "exe"
    proc_executable.parent.mkdir(parents=True)
    proc_executable.symlink_to(unrelated)

    assert not smoke_test_linux_desktop._process_matches_executable(
        proc_executable, [str(unrelated)], backend
    )
    assert not smoke_test_linux_desktop._process_matches_executable(proc_executable, [], backend)


class _FakeX11Function:
    def __init__(self, callback):
        self.callback = callback
        self.argtypes = None
        self.restype = None

    def __call__(self, *args):
        return self.callback(*args)


class _FakeX11:
    def __init__(self):
        self.closed = False
        self.flushed = False
        self.sent_event = None
        self.XOpenDisplay = _FakeX11Function(lambda name: 123)
        self.XInternAtom = _FakeX11Function(self._intern_atom)
        self.XSendEvent = _FakeX11Function(self._send_event)
        self.XFlush = _FakeX11Function(self._flush)
        self.XCloseDisplay = _FakeX11Function(self._close)

    @staticmethod
    def _intern_atom(display, name, only_if_exists):
        assert display == 123
        assert only_if_exists == 0
        return {b"WM_PROTOCOLS": 11, b"WM_DELETE_WINDOW": 22}[name]

    def _send_event(self, display, window, propagate, event_mask, event_pointer):
        event = event_pointer._obj.xclient
        assert display == 123
        assert window == 42
        assert propagate == 0
        assert event_mask == 0
        assert event.type == 33
        assert event.send_event == 1
        assert event.display == 123
        assert event.window == 42
        assert event.message_type == 11
        assert event.format == 32
        assert event.data[0] == 22
        assert event.data[1] == 0
        self.sent_event = event
        return 1

    def _flush(self, display):
        assert display == 123
        self.flushed = True
        return 1

    def _close(self, display):
        assert display == 123
        self.closed = True
        return 0


def test_request_window_close_sends_graceful_wm_delete_message(monkeypatch):
    fake_x11 = _FakeX11()
    monkeypatch.setattr(smoke_test_linux_desktop.ctypes.util, "find_library", lambda name: "libX11.so.6")
    monkeypatch.setattr(smoke_test_linux_desktop.ctypes, "CDLL", lambda name: fake_x11)

    smoke_test_linux_desktop._request_window_close(42)

    assert fake_x11.sent_event is not None
    assert fake_x11.flushed
    assert fake_x11.closed
