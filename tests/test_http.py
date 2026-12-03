from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import socket
import threading
from unittest.mock import Mock

import pytest
import requests

from research_tools.http import HttpClient, ToolFailure, _PinnedHTTPAdapter, validate_public_url
from conftest import response


@pytest.fixture
def http(monkeypatch):
    client = HttpClient(retries=1)
    monkeypatch.setattr(client, "_pace", Mock())
    monkeypatch.setattr("research_tools.http.time.sleep", Mock())
    return client


def test_retry_then_success(http):
    limited = response(429, headers={"Retry-After": "0"})
    http.session.get = Mock(side_effect=[limited, response(body=b"ok")])
    assert http.read("https://example.org", source="crossref") == b"ok"
    assert http.session.get.call_count == 2
    limited.close.assert_called()


@pytest.mark.parametrize("status,code,retryable", [(404, "not_found", False), (403, "http_error", False), (503, "upstream_error", True), (429, "rate_limited", True)])
def test_http_failures(http, status, code, retryable):
    item = response(status)
    http.session.get = Mock(return_value=item)
    with pytest.raises(ToolFailure) as caught:
        http.read("https://example.org", source="arxiv")
    assert caught.value.error.code == code
    assert caught.value.error.retryable is retryable
    item.close.assert_called()


def test_network_retries(http):
    http.session.get = Mock(side_effect=requests.Timeout("timeout"))
    with pytest.raises(ToolFailure) as caught:
        http.read("https://example.org", source="arxiv")
    assert caught.value.error.retryable
    assert http.session.get.call_count == 2


def test_long_retry_after_is_not_ignored(http):
    http.session.get = Mock(return_value=response(429, headers={"Retry-After": "120"}))
    with pytest.raises(ToolFailure):
        http.read("https://example.org", source="crossref")
    assert http.session.get.call_count == 1


def test_size_limit(http):
    http.session.get = Mock(return_value=response(body=b"12345"))
    with pytest.raises(ToolFailure) as caught:
        http.read("https://example.org", source="arxiv", max_bytes=4)
    assert caught.value.error.code == "too_large"


def test_pacing(monkeypatch):
    client = HttpClient()
    monkeypatch.setattr(HttpClient, "_last_request", {"arxiv": 100})
    monkeypatch.setattr("research_tools.http.time.monotonic", lambda: 101)
    sleep = Mock()
    monkeypatch.setattr("research_tools.http.time.sleep", sleep)
    client._pace("arxiv")
    assert sleep.call_args.args[0] == pytest.approx(2.1)


@pytest.mark.parametrize("url", ["file:///etc/passwd", "http://user:secret@example.org", "http://127.0.0.1:8000/a"])
def test_invalid_urls(url):
    with pytest.raises(ToolFailure):
        validate_public_url(url)


def test_private_dns_and_redirect_blocked(http, monkeypatch):
    monkeypatch.setattr("research_tools.http.socket.getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("127.0.0.1", 80))])
    with pytest.raises(ToolFailure) as caught:
        validate_public_url("http://localhost/file")
    assert caught.value.error.code == "unsafe_url"
    validator = Mock(side_effect=[("93.184.216.34",), ToolFailure("unsafe_url", "Private host")])
    monkeypatch.setattr("research_tools.http.validate_public_url", validator)
    http.session.get = Mock(return_value=response(302, headers={"Location": "http://127.0.0.1/"}))
    with pytest.raises(ToolFailure):
        with http.response("https://example.org/paper", source="pdf", public_only=True):
            pass
    assert http.session.get.call_count == 1
    assert validator.call_count == 2


def test_validate_public_url_returns_the_exact_unique_public_ips(monkeypatch):
    records = [
        (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("8.8.8.8", 443)),
        (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("1.1.1.1", 443)),
        (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("8.8.8.8", 443)),
    ]
    monkeypatch.setattr("research_tools.http.socket.getaddrinfo", lambda *a, **k: records)

    assert validate_public_url("https://papers.example.org/file.pdf") == ("8.8.8.8", "1.1.1.1")


def test_pinned_adapter_prefix_matches_requests_idna_normalization():
    assert HttpClient._pinned_adapter_prefix("https://bücher.example/paper.pdf") == (
        "https://xn--bcher-kva.example/"
    )


def test_public_http_connection_uses_pinned_ip_and_keeps_original_host(monkeypatch):
    observed = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            observed.append(self.headers.get("Host"))
            body = b"pinned"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    client = HttpClient(retries=0)
    original_getaddrinfo = socket.getaddrinfo

    def forbid_hostname_resolution(host, *args, **kwargs):
        if host == "dns-rebind.invalid":
            raise AssertionError("The original hostname must not be resolved during connect")
        return original_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr("research_tools.http.socket.getaddrinfo", forbid_hostname_resolution)
    monkeypatch.setattr(
        "research_tools.http.validate_public_url",
        Mock(return_value=("127.0.0.1",)),
    )
    url = f"http://dns-rebind.invalid:{server.server_port}/paper.pdf"
    try:
        with client.response(url, source="pdf", public_only=True) as item:
            assert item.status_code == 200
            assert b"".join(item.iter_content(32)) == b"pinned"
        assert observed == [f"dns-rebind.invalid:{server.server_port}"]
        # The temporary pinned adapter is removed once the streamed response closes.
        assert not isinstance(client.session.get_adapter(url), _PinnedHTTPAdapter)
    finally:
        client.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_public_request_disables_environment_proxies_and_netrc(http, monkeypatch):
    monkeypatch.setattr(
        "research_tools.http.validate_public_url",
        Mock(return_value=("93.184.216.34",)),
    )
    item = response(body=b"ok")

    def get_without_environment_credentials(_url, **kwargs):
        assert http.session.trust_env is False
        return item

    http.session.get = Mock(side_effect=get_without_environment_credentials)
    original_trust_env = http.session.trust_env

    with http.response("https://example.org/paper.pdf", source="pdf", public_only=True):
        pass

    kwargs = http.session.get.call_args.kwargs
    assert kwargs["proxies"] == {"http": "", "https": ""}
    assert kwargs["headers"]["Connection"] == "close"
    assert http.session.trust_env is original_trust_env


def test_post_json_success(http):
    item = Mock(status_code=200, headers={})
    item.iter_content.return_value = [b'{"results": [{"title": "Example"}]}']
    http.session.post = Mock(return_value=item)
    data = http.post_json(
        "https://api.example.org/search",
        source="web",
        payload={"query": "example"},
        headers={"Authorization": "Bearer test-key"},
    )
    assert data["results"][0]["title"] == "Example"
    assert http.session.post.call_args.kwargs["json"] == {"query": "example"}
    assert http.session.post.call_args.kwargs["headers"]["Authorization"] == "Bearer test-key"
    item.close.assert_called()


def test_post_json_rejects_invalid_api_key_without_retry(http):
    item = Mock(status_code=401, headers={})
    http.session.post = Mock(return_value=item)
    with pytest.raises(ToolFailure) as caught:
        http.post_json("https://api.example.org/search", source="web", payload={"query": "x"})
    assert caught.value.error.code == "invalid_api_key"
    assert not caught.value.error.retryable
    assert http.session.post.call_count == 1
    item.close.assert_called()


def test_searxng_connection_error_is_not_retried_and_ignores_environment_proxy(http):
    http.session.get = Mock(side_effect=requests.ConnectionError("connection refused"))
    with pytest.raises(ToolFailure) as caught:
        with http.response("http://127.0.0.1:18888/search", source="searxng"):
            pass
    assert caught.value.error.code == "network_error"
    assert http.session.get.call_count == 1
    assert http.session.get.call_args.kwargs["proxies"] == {"http": None, "https": None}


def test_malformed_public_url_is_reported_as_tool_failure():
    with pytest.raises(ToolFailure) as caught:
        validate_public_url("http://[invalid")
    assert caught.value.error.code == "unsafe_url"


@pytest.mark.parametrize("status", [406, 429])
def test_arxiv_throttle_without_retry_after_is_not_retried(http, status):
    item = response(status)
    http.session.get = Mock(return_value=item)

    with pytest.raises(ToolFailure) as caught:
        http.read("https://export.arxiv.org/api/query", source="arxiv")

    assert caught.value.error.code == "rate_limited"
    assert caught.value.error.source == "arxiv"
    assert caught.value.error.retryable is True
    assert http.session.get.call_count == 1
    item.close.assert_called()


@pytest.mark.parametrize("status", [406, 429])
def test_arxiv_throttle_with_retry_after_retries_only_after_server_guidance(http, status):
    limited = response(status, headers={"Retry-After": "0"})
    http.session.get = Mock(side_effect=[limited, response(body=b"ok")])

    assert http.read("https://export.arxiv.org/api/query", source="arxiv") == b"ok"
    assert http.session.get.call_count == 2
    limited.close.assert_called()


def _arxiv_process_lock_worker(lock_path, start_event, timestamps):
    import time
    import research_tools.http as http_module

    http_module.ARXIV_REQUEST_INTERVAL = 0.05
    client = HttpClient(retries=0, arxiv_lock_path=lock_path)
    start_event.wait(3)
    with client._arxiv_process_lock() as lock_file:
        client._pace("arxiv", process_lock_file=lock_file)
        timestamps.put(time.monotonic())
        # Simulate consuming a slow streaming API response. The other process
        # must not begin a second arXiv request while this lock is held.
        time.sleep(0.2)
    client.close()


def test_arxiv_pacing_is_shared_between_processes(tmp_path):
    import multiprocessing

    context = multiprocessing.get_context("spawn")
    start_event = context.Event()
    timestamps = context.Queue()
    lock_path = str(tmp_path / "arxiv-request.lock")
    workers = [
        context.Process(target=_arxiv_process_lock_worker, args=(lock_path, start_event, timestamps))
        for _ in range(2)
    ]
    try:
        for worker in workers:
            worker.start()
        start_event.set()
        observed = [timestamps.get(timeout=5) for _ in workers]
        for worker in workers:
            worker.join(timeout=5)
            assert worker.exitcode == 0
        assert abs(observed[1] - observed[0]) >= 0.15
    finally:
        for worker in workers:
            if worker.is_alive():
                worker.terminate()
                worker.join(timeout=2)
        timestamps.close()
        timestamps.join_thread()
