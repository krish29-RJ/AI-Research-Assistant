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
