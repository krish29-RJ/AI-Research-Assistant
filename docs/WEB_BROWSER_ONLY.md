# Browser-only web application

## Product boundary

The deployed web version is a static frontend. Visitors do not install Python, Ollama, SearXNG, a helper, extension, connector or desktop application.

The browser performs:
- PDF parsing and passage retrieval with PDF.js.
- Optional on-device AI inference with WebLLM and WebGPU.
- Academic metadata retrieval from Crossref and OpenAlex.
- Research planning, evidence ranking, report synthesis and exports.
- Temporary PDF library and session history.
- Optional browser-local saved reports.

The web app does not call the repository's Python API, local helper, SQLite history, Ollama, SearXNG, Render, Supabase, a hosted AI API, a proxy, a cloud database or cloud file storage. The existing desktop/backend code is not part of the static web runtime and is not modified by this web conversion.

## Research modes

### Online

The user enters a research question and chooses Run Research. The browser generates up to three search queries locally (the original question plus two focused subqueries) and sends those exact queries as GET parameters to enabled academic metadata providers (Crossref and/or OpenAlex), one subtask at a time. Metadata and abstracts are returned to the browser and may be used by the on-device model. No PDF is uploaded.

General web search is not proxied. Reports provide direct links to arXiv, Google Scholar and Semantic Scholar searches.

### PDF-only

PDFs are read and parsed in the current browser tab. Page-aware passages are ranked locally. No academic provider request is made. If WebGPU is unavailable, the app still provides PDF extraction, keyword relevance and source-page references without hosted AI fallback.

### Hybrid

Before provider requests, the app displays all exact outbound queries (the original question plus locally generated subqueries) and asks the user to confirm. Only those approved query strings are sent to enabled Crossref/OpenAlex endpoints. The original PDF, extracted text, passages, filenames and report are not sent.

## Academic provider constraints

- **Crossref:** The public REST API requires no registration or key. Its current public-pool limit for list/search queries is 1 request per second with one concurrent request. The browser provider client spaces requests, retries transient errors and stops safely on HTTP 429. See [Crossref access and authentication](https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication/).
- **OpenAlex:** The API can be called without a key, but anonymous usage has a small free daily budget (currently $0.10/day) shared by the originating public IP/network. Once exhausted, the service returns rate-limit responses. This app sends no API key, payment credential or prepaid balance and does not fall back to a paid service. Requests stop and display a provider notice on quota exhaustion. See [OpenAlex pricing](https://help.openalex.org/access/pricing/) and [example costs](https://help.openalex.org/access/example-costs/).
- **arXiv:** The public Atom API response currently does not provide browser CORS permission for this static origin. The browser cannot call it directly. The app therefore provides a direct arXiv search link instead of using an unapproved proxy or pretending API search succeeded.
- Provider metadata and abstracts are not equivalent to reading or verifying the full paper. The app labels missing metadata and partial results. AI claims require a second local support assessment with an exact 8–25-word excerpt from the cited source text; the quote is checked for exact substring matching, citation identity and unsupported polarity. This remains a heuristic, not proof of scientific truth.

## Privacy and storage

- PDF bytes are read through the browser File API and passed to PDF.js locally.
- PDF files and extracted passages are not sent to Crossref, OpenAlex, arXiv, an AI provider or a server.
- On-device model inference receives research evidence inside the browser worker. The model weights are downloaded separately from the public model host when the user chooses to load a model.
- There is no analytics, telemetry or report-upload endpoint.
- Default research history and the temporary PDF library live only in page memory and disappear when the tab is closed or refreshed.
- Optional saved reports require an explicit opt-in and a separate Save action. Saved reports exclude PDF passages and raw extracted PDF text.
- The WebLLM model cache is browser-managed and separate from research data. Users can inspect and clear it separately.
- Clearing temporary research data does not clear model weights; clearing the model cache does not delete reports.

## PDF limits and unsupported files

Current client-side limits:
- Up to 5 PDFs in the temporary workspace.
- 20 MB maximum per PDF.
- 250 pages maximum per PDF.
- 1,000,000 extracted characters maximum per PDF.

Text-searchable PDFs are supported. Scanned-image OCR is not implemented. Password-protected PDFs prompt for a password in a local dialog; the password is used only in the current tab, cleared after use, and never stored or transmitted. Corrupt, oversized or unsupported files show an error and are not uploaded.

## Browser AI

- WebLLM runs in a dedicated browser worker and uses WebGPU.
- Available models: Qwen2.5 0.5B (lower memory), 1.5B (balanced default), and 3B (higher quality; about 2.45 GB estimated GPU memory) Instruct MLC quantizations.
- The 1.5B model is the balanced default; users can choose 0.5B for lower memory use or 3B for higher-quality reasoning when device memory allows.
- The first model load downloads public model artifacts; subsequent loads can use the browser model cache.
- The browser must support WebGPU and have enough GPU memory. Unsupported devices retain non-AI research and PDF functionality.
- Model loading errors, device memory failures and cancellations do not trigger hosted AI inference.
- AI claims are displayed only after valid evidence IDs, local text/polarity checks and a second on-device support assessment. That assessment must return an exact 8–25-word contiguous excerpt from a cited abstract or PDF passage; the application verifies the quote is present in that source and limits one quote per source. Unsupported claims are withheld and the summary is assembled only from claims that pass. The support check is heuristic, not proof of scientific correctness; if no claim passes, the app shows an extractive source index. The 0.5B and 1.5B models have run on-device inference. The 3B model has loaded and run inference; its new exact-excerpt verification flow is being retested. No model bypasses citation/evidence validation.

## Cost and availability

The application itself does not require a paid AI API, search API, backend, database, OCR API, file-storage service or Vercel plan upgrade. Model downloads use visitor bandwidth and device resources. Crossref and OpenAlex are public third-party services with their own availability and quotas; free access is not an unlimited service guarantee. Quota exhaustion is handled without paid fallback.

The deployed site uses the existing Vercel project and static export. No server-side research function or environment secret is required.

## Local development

Requirements: Node.js 22+ and npm.

    cd web
    npm ci
    npm run dev

The predev lifecycle builds the browser bundle and local PDF.js worker before Next.js starts.

## Verification commands

    cd web
    npm ci
    npm test
    npm run lint
    npm run typecheck
    npm audit
    npm run build
    npm start

npm start serves the generated out/ static export locally after npm run build.

## Deployment

- Repository: krish29-RJ/AI-Research-Assistant
- Branch: web-version
- Existing Vercel project root: web
- Framework: Next.js static export (output: export)
- Build command: npm run build
- Output directory: out
- Security headers and CSP: vercel.json

The app's static bundles and PDF.js worker are generated before next build. Vercel serves the resulting static assets; it does not run a research backend.

## Known limitations

- arXiv automated API search is blocked by the provider's current CORS response; only direct search links are offered.
- General web crawling/search is not built into this zero-cost browser app.
- Scanned-image OCR is unsupported.
- Encrypted PDFs need to be unlocked and re-saved.
- WebGPU support and model performance vary by browser and device.
- Metadata matching, exact-excerpt support checks and contradiction detection are heuristics; they do not prove a scientific claim.
- Crossref/OpenAlex quotas and availability can change independently of this project.
