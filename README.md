# AI Research Assistant - Research & Tool Integration

**Owner: Ripunjay Roshan**  
**Handover recipient: Shivansh Goel**

This folder contains the research and PDF extraction module for the team project.
It searches arXiv and Crossref, retrieves publication metadata, downloads accessible
PDFs, and extracts text into physical pages and citation-ready chunks. It runs
locally on macOS and can be imported into a Python backend.

## Start here

Python 3.10 or newer is required. A development environment is already installed
in `.venv` in this folder. To use it now:

```bash
source .venv/bin/activate
python examples/demo.py
python -m pytest -q
```

For a fresh checkout or another teammate's computer:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
```

For the exact dependency versions used during handover testing, first install
`requirements-dev.lock`, then run `python -m pip install --no-deps -e .`.
The lock records the development environment; other Python/platform versions may
need the version ranges in `pyproject.toml` instead.

## Run the tools

```bash
# Search both providers; maximum 3 results per provider, then remove duplicates.
research-tools search "solar energy storage" --limit 3

# Search one provider.
research-tools search "machine learning" --source arxiv --limit 3
research-tools search "machine learning" --source crossref --limit 3

# Retrieve publication details for a DOI.
research-tools doi "10.1038/nphys1170"

# Extract a local PDF completely offline.
research-tools --output data/extracted.json extract examples/sample.pdf

# Download a publicly accessible PDF. This prints its saved path in JSON.
research-tools download "https://arxiv.org/pdf/1706.03762"

# Exercise real APIs and a real PDF; writes examples/outputs/live_*.json.
python examples/demo.py --live
```

`python -m research_tools` is an alternative to `research-tools`.
Place global options such as `--output` and `--email` **before** the subcommand.
For Crossref's polite API pool, optionally set your actual contact email:

```bash
export CROSSREF_EMAIL="your-email@example.com"
research-tools search "solar energy" --limit 2
```

No API key or AI model is required. Online searches and downloads need internet.
Local PDF extraction works without internet, Ollama, or an AI model.

## Import into the backend

```python
from research_tools import ResearchClient

with ResearchClient() as tools:
    search = tools.search("solar energy storage", limit=3)
    for paper in search.papers:
        if paper.pdf_url:
            extracted = tools.fetch_and_extract(paper)
            if extracted.document:
                for chunk in extracted.document.chunks:
                    print(chunk.paper_id, chunk.page_number, chunk.text)
            else:
                print(extracted.to_dict()["errors"])

    # Local/offline path: no HTTP request is made.
    offline = tools.extract_pdf("examples/sample.pdf")
    payload = offline.to_dict()  # Plain JSON-serializable dictionary.
```

Check each result's `status`, `errors`, and `warnings`; a partial document may
contain some unusable pages. Extracted passages are evidence candidates. The
verification stage must still decide whether they support a claim.

## What is included

| Requirement | Implementation |
| --- | --- |
| Connect arXiv and Crossref | `providers.py`: Atom search, REST search, DOI lookup |
| Retrieve publication details | Consistent `Paper` records: title, authors, publication date, DOI, abstract, journal, source and PDF links where available |
| Extract PDFs and page references | `pdf.py`: page text, physical page number, PDF page label, stable local IDs, SHA-256, overlapping chunks with character offsets |
| Handle failed searches | Empty, partial, and error results; bounded retries; timeouts; provider errors |
| Handle inaccessible PDFs | Missing links, HTTP failures, paywall/login HTML, file limits, corrupt/encrypted PDFs, blank/scanned pages |
| Test research tools | Deterministic automated tests plus separately recorded live API/PDF checks |
| Document handover | This README, `docs/HANDOVER.md`, `docs/API.md`, `docs/TESTING.md`, examples and JSON outputs |

## Folder guide

```text
src/research_tools/       Importable module and CLI
tests/                   Automated offline tests and provider fixtures
examples/demo.py         Offline demo; optional live smoke check
examples/sample.pdf      Clearly labeled synthetic two-page extraction sample
examples/outputs/        Saved outputs for the handover
docs/                    Integration contract, testing notes, handover checklist
data/pdfs/               Downloaded papers (generated, ignored by Git)
```

## Boundaries and limitations

- Crossref is a metadata service; not every paper has an abstract or direct PDF
  link. A listed publisher PDF link may still be inaccessible.
- Scanned PDFs are detected as having no extractable text; OCR is not included.
  Blank pages can produce the same signal, so warnings do not claim certainty.
- Extraction preserves page provenance, not the visual reading order of complex
  columns, tables, formulas or figures. Check the original document when needed.
- PDF page labels come from PDF metadata. Printed numbers in the page image are
  not inferred; use the physical `page_number` as the reliable locator.
- Requests are serialized within a process. arXiv requests have a 3.1-second
  minimum interval; Crossref requests use a conservative 1-second interval.
  If the backend uses multiple processes, coordinate arXiv access centrally.
- Timeouts limit HTTP connection/read waits. PDF extraction itself has no hard
  execution deadline; the backend can run it in a worker with a task deadline.
- The next project stages add agent planning, local AI analysis, claim
  verification, Flutter screens and final report generation.

## Provider references

- [Official arXiv API manual](https://github.com/arXiv/arxiv-docs/blob/develop/source/help/api/user-manual.md)
- [Crossref REST API](https://www.crossref.org/documentation/retrieve-metadata/rest-api/)
- [Crossref access and identification](https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication/)

These are the provider documentation sources used for the integration. Search
fixtures are explicitly synthetic; `live_*.json` files record actual API calls.
