from unittest.mock import Mock

import pytest
import requests

from research_tools.http import HttpClient, ToolFailure, validate_public_url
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
    validator = Mock(side_effect=[None, ToolFailure("unsafe_url", "Private host")])
    monkeypatch.setattr("research_tools.http.validate_public_url", validator)
    http.session.get = Mock(return_value=response(302, headers={"Location": "http://127.0.0.1/"}))
    with pytest.raises(ToolFailure):
        with http.response("https://example.org/paper", source="pdf", public_only=True):
            pass
    assert http.session.get.call_count == 1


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
