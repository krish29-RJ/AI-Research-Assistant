"""arXiv, Crossref, local SearXNG, and optional legacy Tavily adapters."""
import hashlib
import html
import json
import os
import re
from pathlib import Path
from urllib.parse import quote, urlsplit
import xml.etree.ElementTree as ET

from .http import ToolFailure
from .models import Paper

ATOM = "{http://www.w3.org/2005/Atom}"
ARXIV = "{http://arxiv.org/schemas/atom}"


def clean(value):
    decoded = html.unescape(value or "")
    without_markup = re.sub(r"<[^>]+>", " ", decoded)
    return " ".join(html.unescape(without_markup).split())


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
        authors = [
            name for author in entry.findall(ATOM + "author")
            if (name := clean(author.findtext(ATOM + "name")))
        ]
        published = (entry.findtext(ATOM + "published") or "").strip() or None
        papers.append(Paper(
            paper_id="arxiv:" + url.split("/abs/")[-1], title=title,
            authors=authors,
            published=published, source="arxiv",
            url=url.replace("http://", "https://", 1),
            doi=normalize_doi(entry.findtext(ARXIV + "doi")),
            abstract=clean(entry.findtext(ATOM + "summary")) or None,
            pdf_url=pdf.replace("http://", "https://", 1) if pdf else None,
            journal=clean(entry.findtext(ARXIV + "journal_ref")) or None,
        ))
    return papers


def parse_crossref_item(item):
    if not isinstance(item, dict):
        raise ValueError("Crossref item must be a mapping")

    doi = normalize_doi(item.get("DOI"))
    titles = item.get("title")
    title = clean(titles[0]) if isinstance(titles, (list, tuple)) and titles else ""
    if not doi or not title:
        raise ValueError("Crossref item lacks DOI or title")

    date = None
    for key in ("published", "published-print", "published-online", "issued"):
        date_record = item.get(key)
        if not isinstance(date_record, dict):
            continue
        date_parts = date_record.get("date-parts")
        if not isinstance(date_parts, list) or not date_parts or not isinstance(date_parts[0], list):
            continue
        components = []
        for component in date_parts[0][:3]:
            if not isinstance(component, int) or isinstance(component, bool):
                break
            components.append(component)
        if components:
            date = "-".join(str(value) if index == 0 else f"{value:02d}"
                            for index, value in enumerate(components))
            break

    authors = []
    raw_authors = item.get("author")
    if isinstance(raw_authors, list):
        for author in raw_authors:
            if not isinstance(author, dict):
                continue
            name = clean(" ".join(filter(None, [author.get("given"), author.get("family")])))
            name = name or clean(author.get("name"))
            if name:
                authors.append(name)

    pdf = None
    raw_links = item.get("link")
    if isinstance(raw_links, list):
        pdf = next((
            link.get("URL") for link in raw_links
            if isinstance(link, dict)
            and isinstance(link.get("content-type"), str)
            and link["content-type"].split(";", 1)[0].strip().lower() == "application/pdf"
            and isinstance(link.get("URL"), str) and link["URL"].strip()
        ), None)

    journals = item.get("container-title")
    journal = clean(journals[0]) if isinstance(journals, (list, tuple)) and journals else None
    return Paper("doi:" + doi, title, authors, date, "crossref",
                 item.get("URL") or "https://doi.org/" + doi, doi,
                 clean(item.get("abstract")) or None, pdf, journal or None, item.get("type"))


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
        items = message.get("items") if isinstance(message, dict) else None
        if not isinstance(items, list):
            raise ToolFailure("invalid_response", "Invalid Crossref search items", "crossref")
        papers = []
        for item in items:
            try:
                papers.append(parse_crossref_item(item))
            except (KeyError, ValueError, TypeError, AttributeError):
                # One malformed provider item must not discard valid records in the same response.
                continue
        return papers

    def lookup(self, doi):
        try:
            return parse_crossref_item(self._request("/" + quote(doi, safe="")))
        except (KeyError, ValueError, TypeError, AttributeError) as exc:
            raise ToolFailure("invalid_response", "Invalid Crossref DOI record", "crossref") from exc


def _tavily_key_from_environment():
    """Read a key from env or the ignored project-root .env file."""
    key = os.getenv("TAVILY_API_KEY", "").strip()
    if key:
        return key
    env_path = Path(__file__).resolve().parents[2] / ".env"
    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in lines:
        candidate = line.strip()
        if not candidate or candidate.startswith("#"):
            continue
        if candidate.startswith("export "):
            candidate = candidate[7:].strip()
        name, separator, value = candidate.partition("=")
        if separator and name.strip() == "TAVILY_API_KEY":
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1]
            return value or None
    return None


def parse_tavily_results(payload):
    """Convert Tavily snippets to source-linked web Paper records."""
    if not isinstance(payload, dict) or not isinstance(payload.get("results", []), list):
        raise ToolFailure("invalid_response", "Tavily returned an invalid results list", "web")
    papers = []
    for item in payload.get("results", []):
        if not isinstance(item, dict):
            continue
        title = clean(item.get("title"))
        url = str(item.get("url") or "").strip()
        excerpt = clean(item.get("content"))
        try:
            parsed = urlsplit(url)
        except ValueError:
            continue
        if (
            not title or not excerpt
            or parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
        ):
            continue
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:24]
        published = item.get("published_date")
        papers.append(Paper(
            paper_id=f"web:{digest}", title=title, authors=[],
            published=str(published) if published else None,
            source="web", url=url, abstract=excerpt[:1600],
        ))
    return papers


class SearXNGProvider:
    """General web search through this user's local SearXNG instance."""

    def __init__(self, http, base_url=None):
        self.http = http
        configured = base_url or os.getenv("SEARXNG_BASE_URL", "http://127.0.0.1:18888")
        if "://" not in configured:
            configured = "http://" + configured
        parsed = urlsplit(configured)
        if (
            parsed.scheme != "http"
            or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
            or parsed.username or parsed.password
            or parsed.path not in ("", "/")
            or parsed.query or parsed.fragment
        ):
            raise ValueError("SearXNG must use a local HTTP loopback URL")
        try:
            port = parsed.port or 18888
        except ValueError as exc:
            raise ValueError("SearXNG URL contains an invalid port") from exc
        if not 1 <= port <= 65535:
            raise ValueError("SearXNG URL contains an invalid port")
        host = parsed.hostname
        authority = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
        self.base_url = f"http://{authority}"

    def is_configured(self):
        # The endpoint is always local; readiness is reported separately by the runtime manager.
        return True

    def search(self, query, limit):
        if not isinstance(query, str) or not query.strip():
            raise ToolFailure("invalid_input", "A non-empty web search query is required", "web")
        try:
            payload = json.loads(self.http.read(
                self.base_url + "/search",
                source="searxng",
                params={
                    "q": query.strip()[:2000],
                    "format": "json",
                    "language": "en",
                    "safesearch": 1,
                },
                max_bytes=4 * 1024 * 1024,
            ))
        except (ValueError, TypeError) as exc:
            raise ToolFailure("invalid_response", "Local SearXNG returned invalid JSON", "web") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
            raise ToolFailure("invalid_response", "Local SearXNG returned an invalid results list", "web")
        results = []
        for item in payload["results"][: min(max(int(limit), 1), 20)]:
            if not isinstance(item, dict):
                continue
            published = item.get("publishedDate") or item.get("published_date")
            results.append({
                "title": item.get("title"),
                "url": item.get("url"),
                "content": item.get("content") or item.get("description") or "",
                "published_date": published,
            })
        return parse_tavily_results({"results": results})


class TavilyProvider:
    """General web search via Tavily; results are snippets, not full-page text."""

    endpoint = "https://api.tavily.com/search"

    def __init__(self, http):
        self.http = http

    def is_configured(self):
        return bool(_tavily_key_from_environment())

    def search(self, query, limit):
        api_key = _tavily_key_from_environment()
        if not api_key:
            raise ToolFailure(
                "missing_api_key",
                "General web search is not configured. Add TAVILY_API_KEY to the project's .env file.",
                "web",
            )
        if not isinstance(query, str) or not query.strip():
            raise ToolFailure("invalid_input", "A non-empty web search query is required", "web")
        payload = {
            "query": query.strip()[:2000],
            "search_depth": "basic",
            "max_results": min(max(int(limit), 1), 20),
            "topic": "general",
            "include_published_date": True,
            "include_answer": False,
            "include_raw_content": False,
            "safe_search": True,
            "language": "en",
        }
        data = self.http.post_json(
            self.endpoint, source="web", payload=payload,
            headers={"Authorization": f"Bearer {api_key}"},
        )
        return parse_tavily_results(data)
