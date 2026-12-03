import json
from unittest.mock import Mock

import pytest

from research_tools import Paper, ResearchClient
from research_tools.cli import main
from research_tools.http import ToolFailure
from conftest import response


def paper(source="arxiv", doi="10.1234/example", pdf_url="https://example.org/paper.pdf"):
    return Paper(source + ":test", "A Test Paper", ["Author"], "2026", source,
                 "https://example.org/paper", doi=doi, pdf_url=pdf_url)


@pytest.fixture
def client(tmp_path, monkeypatch):
    client = ResearchClient(download_dir=tmp_path / "downloads", retries=0)
    monkeypatch.setattr(client.http, "_pace", Mock())
    monkeypatch.setattr("research_tools.http.validate_public_url", Mock(return_value=("93.184.216.34",)))
    return client


def test_combined_search_and_dedup(client):
    client.providers["arxiv"].search = Mock(return_value=[paper(doi=None)])
    client.providers["crossref"].search = Mock(return_value=[paper("crossref", pdf_url=None)])
    result = client.search("test")
    assert result.status == "ok" and len(result.papers) == 1
    assert result.papers[0].doi == "10.1234/example"
    assert result.papers[0].pdf_url.endswith("paper.pdf")
    assert json.loads(json.dumps(result.to_dict()))["papers"][0]["title"] == "A Test Paper"


def test_partial_empty_and_total_failure(client):
    client.providers["arxiv"].search = Mock(side_effect=ToolFailure("network_error", "down", "arxiv", True))
    client.providers["crossref"].search = Mock(return_value=[paper("crossref")])
    assert client.search("test").status == "partial"
    client.providers["crossref"].search.return_value = []
    assert client.search("test").status == "partial"
    assert client.search("test", sources=("crossref",)).status == "empty"
    client.providers["crossref"].search.side_effect = ToolFailure("network_error", "down")
    assert client.search("test").status == "error"


@pytest.mark.parametrize("query,options", [("", {}), (None, {}), ("x", {"limit": 0}), ("x", {"limit": 101}), ("x", {"sources": ("unknown",)}), ("x", {"sources": ()})])
def test_bad_input(client, query, options):
    assert client.search(query, **options).errors[0].code == "invalid_input"


def test_lookup(client):
    client.providers["crossref"].lookup = Mock(return_value=paper())
    assert client.lookup_doi("https://doi.org/10.1234/EXAMPLE").status == "ok"
    client.providers["crossref"].lookup.assert_called_once_with("10.1234/example")
    assert client.lookup_doi("bad").status == "error"


def test_download_extract_pipeline(client, sample_pdf):
    client.http.session.get = Mock(return_value=response(body=sample_pdf.read_bytes()))
    result = client.fetch_and_extract(paper())
    assert result.status == "ok"
    assert result.document.paper_id == "arxiv:test"
    assert result.document.page_count == 2
    assert not list(client.download_dir.glob("*.part"))


@pytest.mark.parametrize("body,limit,code", [(b"<html>Login required</html>", 1000, "invalid_pdf"), (b"%PDF-" + b"x" * 100, 10, "too_large")])
def test_bad_download_cleanup(client, body, limit, code):
    client.http.session.get = Mock(return_value=response(body=body))
    result = client.download_pdf(paper(), max_bytes=limit)
    assert result.errors[0].code == code
    assert list(client.download_dir.iterdir()) == []


def test_no_pdf(client):
    assert client.download_pdf(paper(pdf_url=None)).errors[0].code == "no_pdf_url"


def test_cli_offline_and_error(sample_pdf, tmp_path, capsys):
    output = tmp_path / "out.json"
    assert main(["--output", str(output), "extract", str(sample_pdf)]) == 0
    assert json.loads(output.read_text())["document"]["page_count"] == 2
    assert main(["extract", str(tmp_path / "missing.pdf")]) == 1
    assert json.loads(capsys.readouterr().out)["errors"][0]["code"] == "file_not_found"


def test_web_result_is_not_merged_with_same_title_academic_record(client):
    academic = paper("arxiv", doi=None)
    web = Paper(
        "web:123", academic.title, [], "2026", "web",
        "https://example.org/the-same-title",
        abstract="A general web page describing the test paper topic.",
    )
    client.providers["arxiv"].search = Mock(return_value=[academic])
    client.providers["web"].search = Mock(return_value=[web])
    result = client.search("test", sources=("arxiv", "web"))
    assert result.status == "ok"
    assert len(result.papers) == 2
    assert {item.source for item in result.papers} == {"arxiv", "web"}


def test_default_general_web_provider_is_local_searxng():
    from research_tools.client import ResearchClient
    from research_tools.providers import SearXNGProvider

    with ResearchClient(searxng_base_url="http://127.0.0.1:18888") as client:
        provider = client.providers["web"]
        assert isinstance(provider, SearXNGProvider)
        assert provider.base_url == "http://127.0.0.1:18888"
        assert provider.is_configured() is True


def test_download_rejects_blank_explicit_url(client):
    result = client.download_pdf(paper(), url="   ")
    assert result.status == "error"
    assert result.errors[0].code == "no_pdf_url"


def test_download_rejects_large_non_pdf_response_early(client):
    client.http.session.get = Mock(return_value=response(body=b"<html>" + b"x" * 4096))
    result = client.download_pdf(paper())
    assert result.status == "error"
    assert result.errors[0].code == "invalid_pdf"
    assert list(client.download_dir.iterdir()) == []
