"""arXiv Atom and Crossref REST adapters. No API keys required."""
import html
import json
import re
from urllib.parse import quote
import xml.etree.ElementTree as ET

from .http import ToolFailure
from .models import Paper

ATOM = "{http://www.w3.org/2005/Atom}"
ARXIV = "{http://arxiv.org/schemas/atom}"


def clean(value):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", value or "")).split())


def normalize_doi(value):
    if not value:
        return None
    return re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", value.strip(), flags=re.I).lower()


def parse_arxiv(payload):
    try:
        root = ET.fromstring(payload)
    except ET.ParseError as exc:
        raise ToolFailure("invalid_response", "arXiv returned malformed XML", "arxiv") from exc
    if root.tag != ATOM + "feed":
        raise ToolFailure("invalid_response", "arXiv response is not an Atom feed", "arxiv")
    papers = []
    for entry in root.findall(ATOM + "entry"):
        url = entry.findtext(ATOM + "id", "").strip()
        if "/api/errors" in url:
            raise ToolFailure("invalid_query", clean(entry.findtext(ATOM + "summary")), "arxiv")
        title = clean(entry.findtext(ATOM + "title"))
        if not url or not title:
            raise ToolFailure("invalid_response", "arXiv entry lacks an ID or title", "arxiv")
        pdf = next((link.get("href") for link in entry.findall(ATOM + "link")
                    if link.get("type") == "application/pdf" or link.get("title") == "pdf"), None)
        papers.append(Paper(
            paper_id="arxiv:" + url.split("/abs/")[-1], title=title,
            authors=[clean(a.findtext(ATOM + "name")) for a in entry.findall(ATOM + "author")],
            published=entry.findtext(ATOM + "published"), source="arxiv",
            url=url.replace("http://", "https://", 1),
            doi=normalize_doi(entry.findtext(ARXIV + "doi")),
            abstract=clean(entry.findtext(ATOM + "summary")) or None,
            pdf_url=pdf.replace("http://", "https://", 1) if pdf else None,
            journal=clean(entry.findtext(ARXIV + "journal_ref")) or None,
        ))
    return papers


def parse_crossref_item(item):
    doi = normalize_doi(item.get("DOI"))
    titles = item.get("title") or []
    if not doi or not titles:
        raise ValueError("Crossref item lacks DOI or title")
    date = None
    for key in ("published", "published-print", "published-online", "issued"):
        parts = (item.get(key) or {}).get("date-parts") or []
        if parts and parts[0]:
            date = "-".join(str(p) if i == 0 else f"{p:02d}" for i, p in enumerate(parts[0]))
            break
    authors = [clean(" ".join(filter(None, [a.get("given"), a.get("family")]))) or clean(a.get("name"))
               for a in (item.get("author") or [])]
    pdf = next((link.get("URL") for link in (item.get("link") or [])
                if link.get("content-type") == "application/pdf" and link.get("URL")), None)
    journal = item.get("container-title") or []
    return Paper("doi:" + doi, clean(titles[0]), authors, date, "crossref",
                 item.get("URL") or "https://doi.org/" + doi, doi,
                 clean(item.get("abstract")) or None, pdf, clean(journal[0]) if journal else None)


class ArxivProvider:
    def __init__(self, http):
        self.http = http

    def search(self, query, limit):
        return parse_arxiv(self.http.read(
            "https://export.arxiv.org/api/query", source="arxiv",
            params={"search_query": f"all:{query}", "start": 0, "max_results": limit,
                    "sortBy": "relevance", "sortOrder": "descending"},
        ))


class CrossrefProvider:
    def __init__(self, http):
        self.http = http

    def _request(self, suffix="", params=None):
        params = dict(params or {})
        if self.http.email:
            params["mailto"] = self.http.email
        try:
            result = json.loads(self.http.read("https://api.crossref.org/works" + suffix,
                                              source="crossref", params=params))
            if result.get("status") != "ok" or "message" not in result:
                raise ValueError("Missing successful message")
            return result["message"]
        except (ValueError, TypeError, AttributeError) as exc:
            raise ToolFailure("invalid_response", "Crossref returned an invalid response", "crossref") from exc

    def search(self, query, limit):
        message = self._request(params={"query.bibliographic": query, "rows": limit})
        try:
            return [parse_crossref_item(item) for item in message["items"]]
        except (KeyError, ValueError, TypeError, AttributeError) as exc:
            raise ToolFailure("invalid_response", "Invalid Crossref search items", "crossref") from exc

    def lookup(self, doi):
        try:
            return parse_crossref_item(self._request("/" + quote(doi, safe="")))
        except (KeyError, ValueError, TypeError, AttributeError) as exc:
            raise ToolFailure("invalid_response", "Invalid Crossref DOI record", "crossref") from exc
