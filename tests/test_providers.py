import json
from unittest.mock import Mock

import pytest

from research_tools.http import ToolFailure
from research_tools.providers import ArxivProvider, CrossrefProvider, normalize_doi, parse_arxiv, parse_crossref_item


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


def test_normalize_doi_and_sparse_metadata():
    assert normalize_doi("https://doi.org/10.1234/ABC") == "10.1234/abc"
    paper = parse_crossref_item({"DOI": "10.1234/x", "title": ["Title"]})
    assert paper.authors == [] and paper.published is None and paper.abstract is None
