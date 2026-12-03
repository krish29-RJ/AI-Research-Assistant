import json
from unittest.mock import Mock

import pytest

from research_tools.http import ToolFailure
from research_tools.providers import (ArxivProvider, CrossrefProvider, TavilyProvider, clean, normalize_doi, parse_arxiv, parse_crossref_item, parse_tavily_results)


def test_arxiv_metadata(fixture_dir):
    paper = parse_arxiv((fixture_dir / "arxiv.xml").read_bytes())[0]
    assert paper.paper_id == "arxiv:1706.03762v7"
    assert paper.authors == ["Ashish Vaswani"]
    assert paper.doi == "10.5555/3295222.3295349"
    assert paper.pdf_url == "https://arxiv.org/pdf/1706.03762v7"


@pytest.mark.parametrize("payload", [b"broken", b"<html/>"])
def test_invalid_arxiv(payload):
    with pytest.raises(ToolFailure, match="arXiv"):
        parse_arxiv(payload)


def test_arxiv_error_and_empty():
    assert parse_arxiv(b'<feed xmlns="http://www.w3.org/2005/Atom"/>') == []
    with pytest.raises(ToolFailure) as caught:
        parse_arxiv(b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>http://arxiv.org/api/errors#1</id><summary>Bad query</summary></entry></feed>')
    assert caught.value.error.code == "invalid_query"


def test_arxiv_request():
    http = Mock()
    http.read.return_value = b'<feed xmlns="http://www.w3.org/2005/Atom"/>'
    assert ArxivProvider(http).search("solar", 3) == []
    params = http.read.call_args.kwargs["params"]
    assert params["search_query"] == "all:solar"
    assert params["max_results"] == 3


def test_crossref_request_and_metadata(fixture_dir):
    http = Mock(email="team@example.org")
    http.read.return_value = (fixture_dir / "crossref.json").read_bytes()
    paper = CrossrefProvider(http).search("attention", 2)[0]
    assert paper.published == "2017"
    assert paper.abstract == "Fixture abstract ."
    assert paper.pdf_url is None
    assert http.read.call_args.kwargs["params"]["mailto"] == "team@example.org"


def test_crossref_lookup_encodes_doi(fixture_dir):
    http = Mock(email=None)
    message = json.loads((fixture_dir / "crossref.json").read_text())["message"]["items"][0]
    message["link"] = [{"content-type": "application/pdf", "URL": "https://example.org/p.pdf"}]
    http.read.return_value = json.dumps({"status": "ok", "message": message}).encode()
    assert CrossrefProvider(http).lookup("10.5555/example").pdf_url.endswith("p.pdf")
    assert http.read.call_args.args[0].endswith("10.5555%2Fexample")


@pytest.mark.parametrize("body", [b"not json", b"[]", b'{"status":"failed"}', b'{"status":"ok","message":{}}'])
def test_bad_crossref(body):
    http = Mock(email=None)
    http.read.return_value = body
    with pytest.raises(ToolFailure):
        CrossrefProvider(http).search("query", 1)


def test_crossref_parser_preserves_work_type():
    paper = parse_crossref_item({"DOI": "10.1234/example", "title": ["Research figure"], "type": "component"})
    assert paper.item_type == "component"



def test_clean_removes_html_markup_before_and_after_entity_decoding():
    assert clean("&lt;p&gt;&lt;span&gt;Solar &amp;amp; storage&lt;/span&gt;&lt;/p&gt;") == "Solar & storage"
    assert clean("<jats:p>Evidence with <jats:italic>emphasis</jats:italic>.</jats:p>") == "Evidence with emphasis ."
    assert clean(None) == ""

def test_normalize_doi_and_sparse_metadata():
    assert normalize_doi("https://doi.org/10.1234/ABC") == "10.1234/abc"
    paper = parse_crossref_item({"DOI": "10.1234/x", "title": ["Title"]})
    assert paper.authors == [] and paper.published is None and paper.abstract is None


def test_parse_tavily_results_preserves_source_metadata():
    papers = parse_tavily_results({
        "results": [
            {
                "title": "Newton School of Technology",
                "url": "https://example.edu/about",
                "content": "Newton School of Technology provides technology education.",
                "published_date": "2026-11-20",
            },
            {
                "title": "Unsafe result",
                "url": "javascript:alert(1)",
                "content": "Must not be retained.",
            },
        ]
    })
    assert len(papers) == 1
    assert papers[0].source == "web"
    assert papers[0].title == "Newton School of Technology"
    assert papers[0].url == "https://example.edu/about"
    assert papers[0].published == "2026-11-20"
    assert "technology education" in papers[0].abstract
    assert papers[0].paper_id.startswith("web:")


def test_tavily_provider_uses_server_side_bearer_key(monkeypatch):
    http = Mock()
    http.post_json.return_value = {
        "results": [{
            "title": "Official institution page",
            "url": "https://example.edu/",
            "content": "Newton School of Technology official information.",
        }]
    }
    monkeypatch.setattr(
        "research_tools.providers._tavily_key_from_environment",
        lambda: "test-only-key",
    )
    provider = TavilyProvider(http)
    papers = provider.search("newton school technology", 3)
    assert len(papers) == 1
    assert papers[0].source == "web"
    kwargs = http.post_json.call_args.kwargs
    assert http.post_json.call_args.args[0] == "https://api.tavily.com/search"
    assert kwargs["source"] == "web"
    assert kwargs["payload"]["search_depth"] == "basic"
    assert kwargs["payload"]["max_results"] == 3
    assert kwargs["payload"]["include_raw_content"] is False
    assert kwargs["payload"]["include_answer"] is False
    assert kwargs["headers"]["Authorization"] == "Bearer test-only-key"


def test_tavily_provider_reports_missing_key_without_network(monkeypatch):
    http = Mock()
    monkeypatch.setattr(
        "research_tools.providers._tavily_key_from_environment",
        lambda: None,
    )
    with pytest.raises(ToolFailure) as caught:
        TavilyProvider(http).search("newton school technology", 3)
    assert caught.value.error.code == "missing_api_key"
    http.post_json.assert_not_called()


def test_searxng_provider_requests_local_json_and_maps_web_results():
    from research_tools.providers import SearXNGProvider

    class FakeHttp:
        def __init__(self):
            self.calls = []

        def read(self, url, **kwargs):
            self.calls.append((url, kwargs))
            return json.dumps({"results": [{
                "title": "Local SearXNG result",
                "url": "https://example.org/paper",
                "content": "A research abstract from the local metasearch engine.",
                "publishedDate": "2026-11-30T00:00:00+00:00",
            }]})

    http = FakeHttp()
    provider = SearXNGProvider(http, base_url="http://127.0.0.1:18888")
    papers = provider.search("local private search", 4)
    assert len(papers) == 1
    assert papers[0].source == "web"
    assert papers[0].title == "Local SearXNG result"
    assert papers[0].published == "2026-11-30T00:00:00+00:00"
    url, kwargs = http.calls[0]
    assert url == "http://127.0.0.1:18888/search"
    assert kwargs["params"]["format"] == "json"
    assert kwargs["params"]["q"] == "local private search"


def test_searxng_provider_rejects_any_non_loopback_endpoint():
    from research_tools.providers import SearXNGProvider

    for url in (
        "https://127.0.0.1:18888",
        "http://example.com:18888",
        "http://192.168.1.2:18888",
    ):
        with pytest.raises(ValueError, match="loopback"):
            SearXNGProvider(object(), base_url=url)


def test_searxng_provider_defaults_port_to_18888():
    provider = __import__("research_tools.providers", fromlist=["SearXNGProvider"]).SearXNGProvider(
        object(), base_url="http://127.0.0.1"
    )
    assert provider.base_url == "http://127.0.0.1:18888"


def test_crossref_search_skips_malformed_items_and_keeps_valid_records():
    http = Mock(email=None)
    http.read.return_value = json.dumps({
        "status": "ok",
        "message": {
            "items": [
                {"DOI": "10.1234/untitled", "title": []},
                None,
                {
                    "DOI": "10.1234/valid",
                    "title": ["Valid Crossref Paper"],
                    "published": {"date-parts": [[2025, None]]},
                    "author": [None, {"given": "Ada", "family": "Lovelace"}],
                    "link": [{"content-type": "application/pdf; charset=utf-8", "URL": "https://example.org/valid.pdf"}],
                },
            ]
        },
    }).encode()
    papers = CrossrefProvider(http).search("valid", 3)
    assert len(papers) == 1
    assert papers[0].doi == "10.1234/valid"
    assert papers[0].published == "2025"
    assert papers[0].authors == ["Ada Lovelace"]
    assert papers[0].pdf_url == "https://example.org/valid.pdf"
