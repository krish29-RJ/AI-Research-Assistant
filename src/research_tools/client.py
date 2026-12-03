"""Public integration surface for the next project member."""
import hashlib
from pathlib import Path
import re
import tempfile

from .http import HttpClient, ToolFailure
from .models import ToolError, ToolResult
from .pdf import extract_pdf
from .providers import ArxivProvider, CrossrefProvider, SearXNGProvider, normalize_doi
from .paths import get_data_path


def deduplicate(papers):
    """Merge exact DOI/title duplicates while retaining the preferred PDF link."""
    result = []
    for paper in papers:
        title = " ".join(re.findall(r"\w+", paper.title.casefold()))
        if paper.source == "web":
            web_url = paper.url.rstrip("/").casefold()
            existing = next(
                (p for p in result if p.source == "web" and p.url.rstrip("/").casefold() == web_url),
                None,
            )
        else:
            existing = next((p for p in result if p.source != "web" and (
                (p.doi and paper.doi and p.doi == paper.doi)
                or (title and title == " ".join(re.findall(r"\w+", p.title.casefold()))
                    and not (p.doi and paper.doi and p.doi != paper.doi))
            )), None)
        if existing is None:
            result.append(paper)
        else:
            for key in ("doi", "abstract", "pdf_url", "journal", "published"):
                if not getattr(existing, key):
                    setattr(existing, key, getattr(paper, key))
            if not existing.authors:
                existing.authors = paper.authors
    return result


class ResearchClient:
    def __init__(self, *, email=None, timeout=30, retries=2, download_dir=None, searxng_base_url=None):
        self.http = HttpClient(email=email, timeout=timeout, retries=retries)
        self.providers = {
            "arxiv": ArxivProvider(self.http),
            "crossref": CrossrefProvider(self.http),
            "web": SearXNGProvider(self.http, base_url=searxng_base_url),
        }
        self.web_search_enabled = True
        self.download_dir = Path(download_dir).expanduser() if download_dir is not None else get_data_path("pdfs")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        self.http.close()

    def search(self, query, *, sources=("arxiv", "crossref"), limit=5):
        """Search each selected provider; limit is per provider, not total."""
        if (not isinstance(query, str) or not query.strip() or len(query) > 2000
                or not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 100
                or not isinstance(sources, (list, tuple)) or not sources
                or any(s not in self.providers for s in sources)):
            return ToolResult("error", errors=[ToolError("invalid_input", "Provide a query, valid sources and limit 1-100")])
        papers, errors = [], []
        successes = 0
        for source in dict.fromkeys(sources):
            try:
                papers.extend(self.providers[source].search(query.strip(), limit))
                successes += 1
            except ToolFailure as exc:
                errors.append(exc.error)
        papers = deduplicate(papers)
        status = "partial" if errors and successes else "error" if errors else "ok" if papers else "empty"
        return ToolResult(status, papers=papers, errors=errors)

    def lookup_doi(self, doi):
        if not isinstance(doi, str):
            return ToolResult("error", errors=[ToolError("invalid_input", "Provide a DOI string")])
        doi = normalize_doi(doi)
        if not doi or not re.fullmatch(r"10\.\d{4,9}/\S+", doi):
            return ToolResult("error", errors=[ToolError("invalid_input", "Invalid DOI")])
        try:
            return ToolResult("ok", papers=[self.providers["crossref"].lookup(doi)])
        except ToolFailure as exc:
            return ToolResult("error", errors=[exc.error])

    def download_pdf(self, paper=None, *, url=None, max_bytes=50 * 1024 * 1024):
        url = url if url is not None else (paper.pdf_url if paper else None)
        if not url or (isinstance(url, str) and not url.strip()):
            return ToolResult("error", errors=[ToolError("no_pdf_url", "No direct PDF URL is available")])
        if not isinstance(url, str) or max_bytes < 1:
            return ToolResult("error", errors=[ToolError("invalid_input", "Invalid URL or size limit")])
        url = url.strip()
        temporary = None
        try:
            self.download_dir.mkdir(parents=True, exist_ok=True)
            destination = self.download_dir / (hashlib.sha256(url.encode()).hexdigest() + ".pdf")
            # arXiv downloads share the same serialized request pacing as its API.
            from urllib.parse import urlsplit
            host = urlsplit(url).hostname or ""
            source = "arxiv" if host == "arxiv.org" or host.endswith(".arxiv.org") else "pdf"
            with self.http.response(url, source=source, public_only=True) as response:
                size, header = 0, b""
                with tempfile.NamedTemporaryFile(dir=self.download_dir, suffix=".part", delete=False) as file:
                    temporary = Path(file.name)
                    for block in response.iter_content(64 * 1024):
                        size += len(block)
                        if size > max_bytes:
                            raise ToolFailure("too_large", f"PDF exceeds {max_bytes} bytes", source)
                        if len(header) < 1024:
                            header = (header + block)[:1024]
                        if size >= 1024 and b"%PDF-" not in header:
                            raise ToolFailure(
                                "invalid_pdf",
                                "URL returned non-PDF content (possibly a login or paywall)",
                                source,
                            )
                        file.write(block)
                if b"%PDF-" not in header:
                    raise ToolFailure("invalid_pdf", "URL returned non-PDF content (possibly a login or paywall)", source)
            temporary.replace(destination)
            return ToolResult("ok", path=str(destination.resolve()))
        except ToolFailure as exc:
            return ToolResult("error", errors=[exc.error])
        except (OSError, ValueError) as exc:
            return ToolResult("error", errors=[ToolError("download_failed", str(exc))])
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def extract_pdf(self, path, **options):
        return extract_pdf(path, **options)

    def fetch_and_extract(self, paper, **options):
        downloaded = self.download_pdf(paper)
        if downloaded.status != "ok":
            return downloaded
        return extract_pdf(downloaded.path, paper_id=paper.paper_id, **options)
