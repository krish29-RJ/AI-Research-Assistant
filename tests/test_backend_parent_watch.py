import threading
import time

from runtime.backend_entry import _parent_process_is_alive, _watch_desktop_parent


class FakeServer:
    def __init__(self):
        self.should_exit = False


def test_unix_parent_watch_accepts_current_parent(monkeypatch):
    monkeypatch.setattr("runtime.backend_entry.sys.platform", "darwin")
    monkeypatch.setattr("runtime.backend_entry.os.getppid", lambda: 4321)
    assert _parent_process_is_alive(4321) is True
    assert _parent_process_is_alive(4322) is False


def test_parent_watch_requests_graceful_server_shutdown_when_parent_disappears():
    server = FakeServer()
    stop_event = threading.Event()
    checks = iter([True, True, False])
    thread = threading.Thread(
        target=_watch_desktop_parent,
        args=(server, 4321, stop_event),
        kwargs={"is_alive": lambda _pid: next(checks), "interval": 0.005},
    )
    thread.start()
    thread.join(timeout=1)
    assert not thread.is_alive()
    assert server.should_exit is True


def test_parent_watch_stops_without_shutdown_when_backend_is_stopping():
    server = FakeServer()
    stop_event = threading.Event()
    thread = threading.Thread(
        target=_watch_desktop_parent,
        args=(server, 4321, stop_event),
        kwargs={"is_alive": lambda _pid: True, "interval": 0.005},
    )
    thread.start()
    time.sleep(0.02)
    stop_event.set()
    thread.join(timeout=1)
    assert not thread.is_alive()
    assert server.should_exit is False
