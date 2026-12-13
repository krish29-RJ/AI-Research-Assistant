# AI Research Assistant

A public browser-based research workspace backed by a private local research engine. The website is hosted on Vercel; each visitor runs the Python backend, Ollama and SearXNG on their own computer.

**The web interface preserves the original application's design and workflows.** It is not a new chatbot or a hosted AI service.

## How it works

```text
Visitor's browser
  └── Vercel website (Next.js + original UI)
        │ user-approved, origin-bound loopback pairing
        ▼
Visitor's computer — 127.0.0.1:8000
  └── Python local helper / FastAPI
        ├── Ollama — visitor's local AI model
        ├── SearXNG — visitor's local web search
        ├── Local PDF indexing and retrieval
        ├── Research agent and evidence verification
        ├── SQLite research history
        └── Markdown / HTML / PDF report export
```

Vercel serves only the frontend. It does not process visitors' PDFs, run their AI models, host their SearXNG instance, or store their research history.

A browser cannot silently install software or start local processes. Visitors install and start the local Python helper once. The website pairs directly with that helper after the user selects Connect; no browser extension or manual session-token copying is required. Chromium-based browsers may ask permission before the website contacts the local helper.

## Features

- Original research workspace and interface, served from `ui/index.html`.
- Online research through local SearXNG plus arXiv and Crossref.
- Offline private PDF research using local files and local AI.
- Hybrid research with explicit per-run consent before sending search terms to arXiv and Crossref.
- PDF upload, indexing, page-aware evidence retrieval and source verification.
- Local research history stored in SQLite.
- Evidence-linked findings, claims and citations.
- Markdown, HTML and PDF report exports.
- Local Ollama lifecycle and model catalogue/installation management.
- Local SearXNG installation and lifecycle management, after explicit approval.
- Hardware assessment and model recommendations for the visitor's device.

No paid AI API or paid search API is required by the default architecture. This does not guarantee unlimited service: Vercel, internet providers, external search engines, arXiv and Crossref can apply their own limits or availability policies.

## Local development

### 1. Install Python dependencies

Use Python 3.13 for the checked-in dependency lock.

macOS/Linux:

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes -r requirements-dev.lock
python -m pip install --no-deps --no-build-isolation -e .
```

Windows PowerShell:

```powershell
py -3.13 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --require-hashes -r requirements-dev.lock
python -m pip install --no-deps --no-build-isolation -e .
```

### 2. Start the local helper

From the repository root:

```bash
python scripts/start_web_helper.py --origin http://localhost:3000
```

Keep this terminal open. The helper binds only to loopback and generates a fresh session token internally. The website obtains it directly after the user initiates pairing from the exact approved origin.

### 3. Start the website

In a second terminal:

```bash
cd web
npm install
npm run dev
```

Open http://localhost:3000, allow Loopback Network access if the browser asks, and select Connect. The website pairs directly with the local helper.

## Visitor setup after deployment

Visitors need:

1. Python 3.13 and a local copy of the [AI Research Assistant repository](https://github.com/krish29-RJ/AI-Research-Assistant) at the same release as the website, with its Python dependencies installed.
2. Ollama installed locally with at least one compatible model selected in Settings.
3. SearXNG installed locally and enabled, or installed from the website's Settings page after reviewing the approval prompt.
4. The local helper running with the exact website origin.

Example helper command:

```bash
python scripts/start_web_helper.py --origin https://YOUR-VERCEL-DOMAIN.vercel.app
```

The internal token expires when the helper stops. Visitors keep the terminal open while using the website. The helper approves only the exact origin supplied at startup; use the deployed HTTPS origin for production. Setup details, supported browser permissions, security controls and privacy boundaries are in [docs/WEB_LOCAL_HELPER.md](docs/WEB_LOCAL_HELPER.md).

## Deploy the frontend to Vercel

1. Select this repository in Vercel.
2. Set the project Root Directory to `web`.
3. Use the Next.js framework preset and the default build command.
4. Deploy the frontend.
5. Give visitors the exact production or preview origin for their local-helper command.

The web folder contains the self-contained browser UI at `web/public/index.html`. The root route redirects to it. There are no Vercel rewrites to localhost: on Vercel, localhost would refer to Vercel's own server, not the visitor's computer.

This repository has not been deployed or published as part of the local web conversion.

## Tests and verification

Python backend and research tools:

```bash
source .venv/bin/activate
python -m pytest -q
```

Frontend:

```bash
cd web
npm run lint
npx tsc --noEmit
npm run build
```

The browser UI is also tested with a real headless Chrome session for helper pairing, navigation and responsive layout. See [docs/TESTING.md](docs/TESTING.md) for the current verification record and historical test logs.

## Repository structure

```text
api/                    FastAPI local helper API
core/                   Research agent, Ollama, SearXNG, history, verification
docs/                   Architecture, local helper, privacy and testing
runtime/                Local backend entry point
scripts/                Local web-helper launcher and development utilities
src/research_tools/     arXiv, Crossref, SearXNG and PDF extraction
tests/                  Python API and research regression tests
ui/index.html           Original interface source of truth
web/                    Public Next.js frontend for Vercel
```

## Team responsibilities

| Stage | Owner | Responsibilities |
|---|---|---|
| Research & Tool Integration | Ripunjay Roshan | arXiv, Crossref, PDF extraction and provider integration |
| Agent Logic & Backend | Shivansh Goel | Planning, local AI client and autonomous research workflow |
| Analysis & Verification | Deekshith R | Evidence, citation and contradiction verification |
| UI & Report Generation | Pranav Singh | Original UI, browser integration and report export |

## Important privacy and security boundaries

- The local helper must bind only to loopback; never expose it on `0.0.0.0` or a LAN address.
- The public website must use HTTPS.
- The helper requires a fresh token and an exact approved website origin for API operations.
- DNS-rebinding Host headers are rejected.
- The browser's loopback permission must be granted by the visitor.
- Offline PDFs, uploaded files, history and exports stay in the visitor's local data directory.
- Hybrid mode sends only approved search terms/topic to arXiv and Crossref; it does not upload the PDF or full document text.
- Never disable TLS verification or configure wildcard CORS origins for public use.
