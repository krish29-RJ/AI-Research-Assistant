# Verification record

Verified on November 26, 2026, using Python 3.13.5 on macOS.

## Automated tests

Command: `python -m pytest -q`

Result: **45 passed**.

| Area | Behaviors covered |
| --- | --- |
| arXiv | Metadata/DOI/PDF parsing, request parameters, empty feed, invalid XML, wrong response type, API error entries |
| Crossref | Search metadata, polite-pool email, DOI URL encoding, missing optional metadata, invalid JSON/schema |
| Search orchestration | Duplicate merge, partial results, empty results, complete provider failure, invalid queries/options |
| HTTP | 429/5xx retry, network timeout retry, permanent 403/404, response cleanup, long Retry-After, metadata size limit, arXiv pacing |
| PDF download | Real-PDF bytes through the complete pipeline, missing PDF link, paywall HTML, size limit, temporary-file cleanup |
| URL checks | Invalid URL schemes/credentials/ports, private DNS destinations and redirects to private hosts |
| PDF extraction | Page-local chunks and exact offsets, one-based page numbers, Roman page labels, stable local document IDs |
| Problem PDFs | Missing/corrupt PDFs, password-protected PDFs, blank and partially blank PDFs, file/page/chunk limits |
| CLI | Offline extraction JSON output and nonzero exit on a missing file |

These tests mock external HTTP responses so the suite works offline. The tests
create real small PDFs using ReportLab rather than pretending PDF parsing worked.
The provider fixtures are synthetic and labeled accordingly.

## Live checks

Command: `python examples/demo.py --live`

Observed results saved under `examples/outputs/`:

| Output | Observed result |
| --- | --- |
| `live_search.json` | `ok`; two arXiv and two Crossref records for the sample query |
| `live_doi.json` | `ok`; DOI `10.1038/nphys1170` resolved to a publication record |
| `live_pdf.json` | `ok`; downloaded arXiv paper `2105.02723v1`, extracted all 4 pages into 10 chunks |

Search ordering and results can change. The sample query is a relevance search,
not a guarantee of retrieving an exact paper title. The live PDF was selected
from the actual search results. The downloader's stored file remains under
`data/pdfs/` on this machine and is not needed to run offline tests.

The PDF parser emitted recovery messages about malformed numeric tokens in the
live paper. It still extracted nonempty text from every page. Extraction is not
a guarantee of perfect typography, table structure, formula recognition, or
reading order; the verification stage should inspect evidence in context.

## Sample artifacts

`python examples/demo.py` regenerates the two-page, clearly labeled synthetic
`examples/sample.pdf`, plus:

- `offline_pdf.json`: both physical pages, text and chunks.
- `missing_file.json`: a structured `file_not_found` error.
- `fixture_search.json`: normalized and deduplicated fixture metadata.

The sample PDF was rendered and visually checked. Assertions separately verify
that extracted page content and chunk offsets match the expected pages.

## Repeat the checks

```bash
source .venv/bin/activate
python -m pytest -q
python examples/demo.py
python examples/demo.py --live
```

Inspect `status`, `errors` and `warnings` in live JSON results: the demo saves
failures too, and its process exit code alone does not certify API availability.
External services and PDF access can change after this verification date.
