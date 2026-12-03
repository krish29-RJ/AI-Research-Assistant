# Ripunjay Roshan - handover to Shivansh Goel

## Scope delivered

- arXiv API search and Atom metadata parsing.
- Crossref bibliographic search and individual DOI metadata lookup.
- A consistent Python/JSON paper model and duplicate handling.
- Public PDF download with timeouts, size bounds and cleanup on failure.
- Offline PDF text extraction with physical page references and PDF page labels.
- Evidence chunks with page-local offsets and document fingerprints.
- Structured empty, partial and failure responses with retry guidance.
- Automated tests, an offline demo, saved JSON outputs and live smoke checks.

## Files to read first

1. `README.md`: installation, commands, and scope.
2. `docs/API.md`: callable methods and result contract.
3. `docs/TESTING.md`: verification results and limitations.
4. `examples/outputs/`: actual JSON examples for backend integration.

## Acceptance demonstration

From this folder, activate `.venv` and run:

```bash
python -m pytest -q
python examples/demo.py
research-tools extract examples/sample.pdf
research-tools search "attention is all you need" --limit 2
research-tools doi "10.1038/nphys1170"
python examples/demo.py --live
```

The offline demo regenerates the synthetic sample PDF and three saved results:
page-aware extraction, a missing-file error, and fixture-based search/deduplication.
The live demo saves real search, DOI and PDF extraction results. It can fail or
return partial results when external services are unavailable; inspect its JSON
statuses rather than treating completion of the script as proof of success.

## Shivansh's integration steps

1. From the repository root, use Python 3.13 and install the checked-in, hash-verified development lock: `python -m pip install --require-hashes -r requirements-dev.lock`, then install the project with `python -m pip install --no-deps --no-build-isolation -e .`. See the README for virtual-environment setup.
2. Create one reusable `ResearchClient` per worker/process; close it on shutdown.
3. Call `search()` for the agent's research queries and inspect partial/error states.
4. Select relevant papers; call `fetch_and_extract()` only for accessible PDF links.
5. For offline mode, call `extract_pdf()` on uploaded local files directly.
6. Feed text chunks to the local model, keeping `paper_id`, document hash and
   `page_number` with every evidence passage.
7. Pass claims and their evidence to Deekshith's verification module.
8. Bound the agent's own retries. This module's internal network retries do not
   decide whether to reformulate a research question or seek more evidence.

## Responsibility boundary

This is the completed research-tool module, not the full team application.
Ollama/model integration, planning and autonomous research decisions belong to
Shivansh; claim verification belongs to Deekshith; Flutter and report generation
belong to Pranav. Ripunjay's module supplies source text and locators to these
stages without treating extracted text as verified conclusions.
