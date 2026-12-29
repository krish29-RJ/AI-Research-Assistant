# Research tool integration contract

All public operations return `ToolResult`; call `.to_dict()` to serialize it.
The client is synchronous. An asynchronous backend should call it in a worker
thread/process rather than block its event loop. Use a context manager or call
`close()` when done.

## Operations

| Operation | Inputs | Result payload |
| --- | --- | --- |
| `ResearchClient(email=None, timeout=30, retries=2, download_dir=None, searxng_base_url=None)` | Optional contact email; positive timeout; 0-5 retries; local PDF folder; optional loopback SearXNG URL | Client instance |
| client.search(query, sources=(arxiv, crossref), limit=5) | Nonempty query up to 2000 characters; selected providers; 1-100 results per provider (SearXNG output is capped at 20). Pass `web` explicitly to use local SearXNG. | Deduplicated papers |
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
`abstract`, `pdf_url`, `journal`, and `item_type` (provider work type when available).
Missing optional metadata is `null`; absent authors is `[]`. Dates retain available
precision (year, year-month, date, or arXiv's timestamp). Paper IDs use
`arxiv:<id-with-version>` or `doi:<lowercase-doi>`.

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
temporary files are removed on failure. URL validation rejects non-global IP destinations, pins each approved DNS result for the connection, and revalidates
every redirect. This is a request-level SSRF defense, not a complete network
egress-isolation boundary.


## Local research history API

Completed runs submitted to `POST /api/research/run` are saved automatically
to the visitor's local application-data directory (by default
`data/research_history.sqlite3` inside the local helper checkout). Override it
with `AI_RESEARCH_ASSISTANT_DATA_DIR` or the
more specific `RESEARCH_HISTORY_DB`. The
database stores the complete structured report, including evidence excerpts,
claims, citations, and execution trace. It stays on the local machine.

| Endpoint | Method | Purpose |
| --- | --- | --- |
| `/api/research/history?query=<text>&limit=50` | GET | List newest saved report metadata; optional query search; limit 1-100 |
| `/api/research/history/{id}` | GET | Retrieve a complete saved `ResearchReport` |
| `/api/research/history/{id}` | DELETE | Permanently delete one saved report |

The report response includes `history_id`. Reopened reports can be exported
again using `POST /api/research/export`. Deleting a history item removes the
report snapshot from SQLite; it does not delete the original uploaded PDF or
downloaded source PDF.


## Research relevance pipeline

The research agent normalizes user instructions into a concise search topic.
In Hybrid mode it extracts a topic from the uploaded PDF and uses that same
topic for local passage retrieval and both academic providers (arXiv and
Crossref). Provider results are ranked using normalized term coverage in the
paper title and abstract. Results below the relevance threshold (0.70) and
Crossref component records such as standalone figures are excluded before
they enter the evidence pool.

Execution traces include search_results_filtered and no_relevant_sources
events so rejected records are inspectable. A successful provider response
with no relevant records is not treated as a successful research result. The
report includes research_topic; claim verification separately checks the
cited academic source against that topic before checking text overlap and
polarity. These are heuristic retrieval/verification safeguards, not peer
review or proof of scientific validity. Crossref DOI registration alone does
not imply that a record is peer reviewed.

## Hybrid privacy consent

The `POST /api/research/run` request accepts `hybrid_external_search_approved`, which defaults to `false`. A Hybrid run is rejected unless this field is explicitly `true`; the research agent enforces the same requirement for direct Python callers. The approval applies to one run only and is not saved as a persistent preference. The `POST /api/research/plan` preview remains local and does not contact external academic providers.

Hybrid Mode sends search terms from the user's question and, when the question is generic, a short topic extracted from the uploaded PDF to the external academic providers arXiv and Crossref. The PDF file, full document text and local evidence passages are not included in those provider requests. The public web UI shows a per-run confirmation. CLI users can approve interactively or pass `--approve-hybrid-external-search` after reviewing the disclosure. Without approval, no Hybrid research run is executed and no external academic search is made.

## General web search (Online Mode)

Online Mode uses the user's own local SearXNG service for general web search,
in addition to the arXiv and Crossref scholarly providers. The local research engine's search
adapter accepts only `http://localhost`, `http://127.0.0.1`, or `http://[::1]`
endpoints. Its default address is `http://127.0.0.1:18888`; a different local
loopback port can be configured with `SEARXNG_BASE_URL`.

The web application's Settings page lets the visitor inspect, explicitly
approve, and install the pinned SearXNG source revision and its dependencies
into the local helper's data directory. After installation, the local helper
starts it on loopback when needed. The search adapter requests
`GET /search` with `format=json`; the local settings enable JSON output.
Results retain their title, URL, optional publication date and result snippet.
Snippets are not full-page extraction and general web pages are not treated as
peer-reviewed publications. Online search requires an internet connection for
SearXNG's external search engines; the SearXNG service itself runs locally.

Private PDFs, research history and local model requests are not uploaded to a
hosted SearXNG instance or an application cloud backend. If local SearXNG is
not installed or cannot start, its status is shown as unavailable; academic
arXiv/Crossref retrieval and offline PDF analysis remain separate capabilities.
The old Tavily provider adapter remains only as a legacy optional implementation
and is not the default general-web provider.

See [`SEARXNG_LOCAL_RUNTIME.md`](SEARXNG_LOCAL_RUNTIME.md) for install, runtime,
privacy, platform and support limitations.


## Local Ollama runtime management

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/runtime/ollama` | Inspect the local Ollama installation and API state |
| POST | `/api/runtime/ollama/start` | Reuse an existing service or start a locally installed `ollama serve` process |
| POST | `/api/runtime/ollama/stop` | Stop only a process created by this app |

These routes do not install or upgrade Ollama, and do not download or delete models. Ollama services already running independently are reused and left running when the local helper stops. Missing installations are directed to `https://ollama.com/download` for user-controlled installation.


## Local Ollama model downloads

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/runtime/models` | List the approved model catalogue, locally installed models, available RAM and best-known Ollama storage space |
| POST | `/api/runtime/models/pull` | Start an allowlisted model pull; requires `{"model":"qwen3.5:2b","approved":true}` |
| GET | `/api/runtime/models/pull/current` | Current or most recent in-memory download job |
| GET | `/api/runtime/models/pull/{job_id}` | Read streamed pull progress/result |
| POST | `/api/runtime/models/pull/{job_id}/cancel` | Pause/cancel an active pull; request the same tag again to let Ollama resume |

A model pull is never triggered by reading the catalogue. The web UI must display a separate approval dialog and send `approved: true` only after the visitor confirms. Downloads are performed by the local Ollama service, not by a hosted application backend. The manager verifies the Ollama pull stream's SHA-256 verification status and the final local model digest. See [`OLLAMA_MODEL_DOWNLOADS.md`](OLLAMA_MODEL_DOWNLOADS.md).


## Local SearXNG runtime management

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/runtime/searxng` | Inspect the per-user SearXNG component and local service |
| POST | `/api/runtime/searxng/install` | Start pinned local installation; JSON body must include `{"approved":true}` |
| POST | `/api/runtime/searxng/start` | Reuse an existing local SearXNG or start the app-owned process |
| POST | `/api/runtime/searxng/stop` | Stop only the exact SearXNG process launched by this app |

Installation downloads source and dependencies after separate user approval.
It does not use Docker, administrator permissions, system services, or a
hosted search endpoint. Native Waitress hosting is experimental rather than
upstream-certified; physical Windows and Linux testing remains required.
