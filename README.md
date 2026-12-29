# AI Research Assistant

An installation-free academic research website. The web version is hosted as a static application on the existing Vercel project; PDF processing, research orchestration, optional AI inference and report generation run in the visitor's browser.

## Browser-only web version

The current web implementation is on the existing GitHub branch named web-version.

Visitors do not install or run:
- Python or a local helper
- Ollama or SearXNG
- A browser extension or connector
- A desktop application
- A research backend or local service

### Architecture

    Visitor browser
      ├── Existing Vercel static website (Next.js export)
      ├── PDF.js — local PDF parsing and page-aware passage retrieval
      ├── WebLLM + WebGPU — optional on-device AI inference
      ├── Crossref / OpenAlex — public academic metadata queries
      ├── Browser memory — temporary PDFs and session reports
      └── Browser downloads — Markdown, HTML and PDF exports

No research backend, cloud database, cloud file storage, paid AI endpoint, paid search API, proxy or hosted inference is required by the web app.

## Research features

- Online academic metadata search through Crossref and OpenAlex.
- PDF-only research from files loaded into the current browser tab.
- Hybrid research with explicit approval of every exact outbound query (the original question plus locally generated subqueries) before academic providers are contacted.
- Browser-only PDF extraction, page citations, passage ranking and evidence organization.
- Optional local WebGPU AI synthesis using Qwen2.5 0.5B (low memory), 1.5B (balanced default), or 3B (higher quality) MLC quantized models.
- Source metadata validation, citation references, heuristic claim matching and potential contradiction flags.
- Session-only history and temporary PDF library.
- Optional browser-local saved reports that exclude PDF passages.
- Markdown, HTML and direct PDF downloads.
- Separate controls for temporary research data and the browser's cached model files.

## Privacy and zero-cost design

- Original PDFs and extracted PDF text are never uploaded or sent to an external AI provider.
- PDF-only mode makes no academic provider requests.
- Hybrid mode sends only the exact approved search queries; it never sends the PDF, extracted passages, filename or report.
- AI inference stays on the visitor's WebGPU device. Unsupported devices receive non-AI research functionality; there is no hosted AI fallback. AI claims are shown only when their evidence IDs are valid, cited-text overlap passes local checks and the output is not merely a source title or verbatim copy; this is not scientific proof. The 0.5B and 1.5B models have completed local WebGPU inference tests, but their outputs can fail strict citation/evidence validation; the 3B model is undergoing runtime verification.
- Default history is memory-only. Optional saved reports require explicit user choice and omit extracted PDF passages.
- Model weights are downloaded and cached separately from research data.
- No analytics, telemetry, cloud research database, file storage or paid fallback is configured.

Free third-party access is subject to provider limits and availability. Crossref's public search/query pool currently allows one query request per second and one concurrent query. OpenAlex anonymous access has a small free daily usage budget (currently $0.10/day) shared by the originating public IP/network; the app uses no API key or payment credential and stops on quota errors. The arXiv Atom API does not currently permit browser CORS from this static site, so the app offers direct arXiv search links instead of using a proxy. General web search is linked out to public search pages rather than proxied.

## Supported PDF scope

- Up to 5 PDFs in a tab session.
- 20 MB maximum per PDF.
- 250 pages maximum per PDF.
- 1,000,000 extracted characters maximum per PDF.
- Text-searchable PDFs only. Scanned-image OCR is not implemented. PDF export uses standard fonts and may replace non-Latin glyphs; Markdown/HTML preserve Unicode.
- Password-protected PDFs can be unlocked in the current tab with the password supplied by the user; the password is used only for that PDF.js session and is not persisted.

Metadata and heuristic matching do not prove that a paper supports a scientific claim. Review full papers, methods and citations before relying on conclusions.

## Develop and test

Requirements: Node.js 22+ and npm.

    cd web
    npm ci
    npm run dev

The predev lifecycle generates the browser app bundle and workers.

Run the verification suite and production build:

    npm test
    npm run lint
    npm run typecheck
    npm audit
    npm run build

Preview the generated static export after building:

    npm start

The full architecture, privacy boundaries, provider policies, browser requirements and limitations are documented in [docs/WEB_BROWSER_ONLY.md](docs/WEB_BROWSER_ONLY.md). The previous local-helper architecture is marked retired in [docs/WEB_LOCAL_HELPER.md](docs/WEB_LOCAL_HELPER.md).

## Deploy the existing web project

- Repository: krish29-RJ/AI-Research-Assistant
- Branch: web-version only
- Vercel project: ai-research-assistant
- Root directory: web
- Framework: Next.js static export
- Build command: npm run build
- Output directory: out
- Security headers and CSP: web/vercel.json

No production environment variables or backend services are required. The web conversion does not modify the separate desktop/backend implementation in this repository.
