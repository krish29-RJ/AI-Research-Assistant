# AI Research Assistant — Browser-only Web App

This folder contains the installation-free web version deployed from the existing Vercel project. The public website is a static Next.js export; research work happens in the visitor's browser.

Visitors do not install Python, Ollama, SearXNG, a local helper, browser extension, connector or desktop app.

## Browser capabilities

- WebLLM + WebGPU for optional on-device AI inference.
- PDF.js for browser-local PDF parsing, page-aware passages and retrieval.
- Crossref and OpenAlex public academic metadata search.
- Direct arXiv, Google Scholar and Semantic Scholar search links where browser API access is unavailable.
- Online, PDF-only and consent-gated Hybrid research modes.
- Evidence organization, citation metadata validation, exact-excerpt AI claim support checks and heuristic contradiction flags.
- Session-only research history and temporary PDF library.
- Optional browser-local saved reports, excluding PDF passages.
- Direct Markdown, HTML and PDF report downloads.
- Separate model-cache inspection and deletion.

## Privacy and cost boundaries

- Original PDFs and extracted PDF text are never uploaded or sent to external AI providers.
- PDF-only mode makes no academic provider requests.
- Hybrid mode asks for explicit approval of all exact outbound queries (the original question plus locally generated subqueries) before contacting Crossref/OpenAlex.
- AI inference runs on the visitor's WebGPU device. There is no hosted AI fallback.
- No research backend, cloud database, cloud file storage, analytics or telemetry is required.
- No paid AI/search/OCR API, proxy, paid fallback or plan upgrade is configured.
- OpenAlex anonymous access currently has a small free daily budget shared by the visitor's public IP/network. No API key or payment method is configured; requests stop on quota errors.
- Crossref public search requests are spaced to respect its public-pool query limit.
- arXiv's Atom API does not currently allow browser CORS from this static site; the app links directly to arXiv search rather than proxying it.

## PDF support

- Up to 5 PDFs per tab session.
- 20 MB per file.
- 250 pages per file.
- 1,000,000 extracted characters per file.
- Text-searchable PDFs only. Scanned-image OCR is not supported. PDF export uses standard fonts and may replace non-Latin glyphs; Markdown/HTML preserve Unicode.
- Password-protected PDFs prompt for a password in a local dialog; the password is used only in the current tab, cleared after use, and never stored or transmitted.

## Browser AI

The default model is Qwen2.5 1.5B Instruct for a balance of quality and memory; Qwen2.5 0.5B is available for lower-memory devices and Qwen2.5 3B for higher-quality local reasoning (about 2.45 GB estimated GPU memory). All use MLC quantizations and load only after user action. Model files download from public model hosting and are cached separately from research data. WebGPU support and GPU memory vary by device. AI claims are shown only when evidence IDs are valid, the claim passes local text and polarity checks, and a second on-device model assessment returns an exact 8–25-word excerpt copied from the cited abstract or PDF passage. The excerpt must match source text exactly and may not be a title or metadata. Claims without a valid excerpt are withheld. This remains a heuristic support check, not scientific proof. The 0.5B and 1.5B models have completed local WebGPU inference tests; the 3B model has loaded and executed inference, and its evidence-checking quality is being retested.

## Local development

Requirements: Node.js 22+ and npm.

    npm ci
    npm run dev

The predev lifecycle generates the browser app bundle, WebLLM worker and PDF.js worker before Next.js starts.

## Tests and production build

    npm test
    npm run lint
    npm run typecheck
    npm audit
    npm run build

To preview the generated static export locally after building:

    npm start

The static export is written to out/. Generated browser bundles and the PDF.js worker are not committed; the build script recreates them from the pinned dependencies.

## Deployment

- Repository: krish29-RJ/AI-Research-Assistant
- Branch: web-version only
- Existing Vercel project: ai-research-assistant
- Vercel root directory: web
- Framework: Next.js static export
- Build command: npm run build
- Output directory: out
- Security headers and Content Security Policy: vercel.json

No production environment variables or backend services are required.

See ../docs/WEB_BROWSER_ONLY.md for the complete architecture, privacy rules, provider limits, supported workflows and known limitations. The old helper design is retained only as historical documentation in ../docs/WEB_LOCAL_HELPER.md.
