# Saved example outputs

Generated on November 26, 2026. All files use the public `ToolResult` envelope.

- `offline_pdf.json`: real extraction from the synthetic `../sample.pdf`.
- `missing_file.json`: expected error for a nonexistent local file.
- `fixture_search.json`: explicitly synthetic provider fixture data, normalized
  and deduplicated. This is not a live search response.
- `live_search.json`: actual arXiv and Crossref search results.
- `live_doi.json`: actual Crossref DOI lookup.
- `live_pdf.json`: actual downloaded research-paper extraction.

Absolute document paths identify where examples were generated. Regenerate with
`python examples/demo.py` or `python examples/demo.py --live` on another machine
to update them. See `docs/TESTING.md` for the live-check record and limitations.
