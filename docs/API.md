# Research tool integration contract

All public operations return `ToolResult`; call `.to_dict()` to serialize it.
The client is synchronous. An asynchronous backend should call it in a worker
thread/process rather than block its event loop. Use a context manager or call
`close()` when done.

## Operations

| Operation | Inputs | Result payload |
| --- | --- | --- |
| `ResearchClient(email=None, timeout=30, retries=2, download_dir="data/pdfs")` | Optional real contact email; positive per-read timeout in seconds; 0-5 retries | Client instance |
| `client.search(query, sources=("arxiv", "crossref"), limit=5)` | Nonempty query up to 2000 characters; selected providers; 1-100 results per provider | Deduplicated `papers` |
| `client.lookup_doi(doi)` | DOI or `https://doi.org/...` URL | One `Paper` on success |
| `client.download_pdf(paper=None, url=None, max_bytes=52428800)` | `Paper.pdf_url` or explicit public HTTP(S) URL | Absolute downloaded `path` |
| `client.extract_pdf(path, **options)` | Local file; no network | `document` |
| `client.fetch_and_extract(paper, **options)` | Paper with a direct PDF URL | Downloaded/extracted `document` |

`extract_pdf` is also exported as a standalone function. Options: `paper_id`,
`password`, `chunk_size=1800`, `overlap=200`, `max_bytes=52428800`, `max_pages=1000`.
Chunk size and overlap count Python string characters, not model tokens.
Constructor configuration errors raise `ValueError`; operational errors return
structured results. The CLI returns exit code 1 for `error`, otherwise 0; callers
must inspect JSON to distinguish `partial`, `empty`, and `ok`.

## Result envelope

```json
{
  "status": "ok",
  "papers": [],
  "document": null,
  "path": null,
  "errors": [],
  "warnings": []
}
```

- `ok`: operation completed with usable results and no reported issues.
- `empty`: all requested searches succeeded but returned no papers.
- `partial`: some providers failed while another succeeded, or a PDF has both
  usable text and empty/failed pages. A partial search can have no papers if its
  successful provider returned none.
- `error`: no requested provider succeeded, the download/extraction failed, or
  a PDF has no extractable text. The last case can still include a document with
  its page statuses so the caller can offer OCR/manual review.

## Paper

Fields: `paper_id`, `title`, `authors`, `published`, `source`, `url`, `doi`,
`abstract`, `pdf_url`, `journal`. Missing optional metadata is `null`; absent
authors is `[]`. Dates retain available precision (year, year-month, date, or
arXiv's timestamp). Paper IDs use `arxiv:<id-with-version>` or `doi:<lowercase-doi>`.

Search deduplicates on DOI, or on punctuation-normalized title when there are no
conflicting DOIs. It keeps the first provider's ID/source/URL and fills missing
metadata from the duplicate, especially DOI/PDF URL. Title matching is a
heuristic; use individual-provider searches when separate versions matter.

## Document and evidence references

`document` contains `paper_id`, absolute `path`, `sha256`, `page_count`, `pages`,
and `chunks`. Without an explicit ID, local documents use `local:<sha256>`.

Each page contains:

```json
{"page_number": 2, "page_label": "ii", "text": "Extracted text...", "status": "ok"}
```

`page_number` is always the physical one-based page. `page_label` is the PDF's
metadata label or its physical number as a string. Page status is `ok`,
`no_text`, or `error`. Empty/failed pages remain in the list to preserve numbering.

Each chunk contains `chunk_id`, `paper_id`, `page_number`, `page_label`,
`start_char`, `end_char`, and `text`. It belongs to exactly one page. Offsets are
zero-based and end-exclusive; this invariant is tested:

```python
chunk.text == document.pages[chunk.page_number - 1].text[chunk.start_char:chunk.end_char]
```

The backend should save the paper metadata, document SHA-256, page references,
and original chunk text with each finding. Use the hash to detect source changes.
Overlapping chunks repeat text deliberately; don't count overlap as independent
evidence. This module does not generate or verify claims.

## Errors and recovery

Every error has `code`, `message`, optional `source`, and `retryable`.

| Error codes | Recommended backend behavior |
| --- | --- |
| `invalid_input`, `invalid_query` | Correct input/query |
| `network_error`, `rate_limited`, `upstream_error` | Bounded later retry; inspect `retryable` |
| `not_found`, `http_error` | Try another source; HTTP 403 may indicate restricted access |
| `invalid_response`, `redirect_error` | Record provider problem; don't interpret response as research evidence |
| `no_pdf_url` | Keep metadata and skip PDF analysis, or provide a local file |
| `unsafe_url` | Use a public HTTP(S) URL; local PDFs go through `extract_pdf` |
| `too_large`, `too_many_pages` | Use a smaller document or explicitly adjust configured limits |
| `download_failed`, `file_not_found` | Check local paths and write permissions |
| `invalid_pdf`, `encrypted_pdf` | Supply a valid PDF/password or another copy |
| `page_extraction_failed`, `no_extractable_text` | Inspect page warnings; offer OCR/manual review |

HTTP 429 and 5xx failures have bounded retries, as do connection failures.
`Retry-After` seconds and HTTP dates are respected. A requested delay above 60
seconds is returned as a retryable error instead of blocking the tool. Errors
during streaming are surfaced so the backend can retry the whole operation.
PDF downloads use size limits, header checks and atomic file replacement;
temporary files are removed on failure. URL validation blocks obvious private
destinations and checks redirects; it is not a complete network isolation layer.
