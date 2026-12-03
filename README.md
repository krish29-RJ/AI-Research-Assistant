# Autonomous AI Research Assistant

A research assistant for general web search, arXiv/Crossref academic retrieval, local PDF analysis, evidence-linked claims, and structured report export. Built for the Agentic AI Course Project (AI-IA).

## Current implementation status (December 3, 2026)

- **Python research backend:** the automated test suite passes; local PDF indexing and library management (upload, search, open, and confirmed deletion), online academic-provider retrieval, evidence-linked reports, and Markdown/HTML/PDF export are implemented.
- **Local model:** Ollama is optional. When the configured model is available, the agent requests evidence-referenced synthesis and rejects unsupported claim references; otherwise it uses extractive findings. Offline uploaded-PDF translation never uses the external HTTP fallback; external translation is opt-in for provider-sourced research text.
- **Flutter desktop:** the standalone macOS/Windows/Linux app uses a native Flutter GUI, native file/save dialogs, an integrated PDF Library (upload, search, open, select for research, and confirmed deletion), research history, model management, and report export.
- **Research history:** every completed run is saved locally in SQLite. Development runs retain the existing `data/research_history.sqlite3`; packaged desktop builds store history and user files in the operating system's per-user application-data folder.
- **Android:** the Android simulation mode and fake MethodChannel bridge have been removed. The generated Flutter Android platform folder remains only as a basic client scaffold; native on-device AI is not implemented.
- **Research quality gate:** web and academic records are topic-filtered; metadata-only records and publisher boilerplate are excluded from substantive claim evidence. Deep-PDF passages are ranked by topic relevance across distinct pages. Local-model findings must cite their own supporting passages, and the model receives a source-diverse evidence set.
- **General web search:** Online Mode can use the user's local SearXNG service alongside arXiv and Crossref. When installed and enabled, SearXNG binds to loopback; searches require internet access to external search engines. No Tavily API key or hosted/shared SearXNG service is required. Web results retain their URLs and search-result snippets; they are not treated as full-page extractions or peer-reviewed sources. Hybrid Mode separately requires explicit per-run approval before search terms from the question or a short topic extracted from the PDF are sent to arXiv and Crossref; the PDF file and full text stay local.
- **Local search runtime:** SearXNG can be installed into a per-user component folder after explicit approval from Flutter's Device Compatibility screen or the browser UI's Settings service manager. Its native Waitress hosting is experimental; Windows/Linux physical-machine validation remains outstanding.
- **Desktop packaging:** the December 3, 2026 GitHub Actions matrix successfully built and packaged macOS ARM64, macOS Intel, Windows x64 and Linux x64 artifacts. These are CI build results; clean-machine installation and manual runtime checks on Windows, Linux and Intel Mac remain outstanding. The macOS app uses bundle identifier `io.github.krish29rj.aiResearchAssistant`; the current test package is ad-hoc signed and not notarized.
- **Research verification:** source-topic relevance, citation validity, text overlap, synthetic-demo exclusion and polarity checks are separate heuristic safeguards, not peer review or proof of scientific truth. PDF keyword/index-term front matter and recognized clipped opening fragments are excluded from claim synthesis while lowercase product names are retained.

## Team Members & Responsibilities

| Stage | Owner | Responsibilities | Status |
| :--- | :--- | :--- | :--- |
| **1. Research & Tool Integration** | **Ripunjay Roshan** | arXiv & Crossref APIs, page-aware PDF extraction, failure handling | Completed |
| **2. Agent Logic & Backend** | **Shivansh Goel** | Planning orchestrator, local Ollama client, autonomous retry loop | Completed |
| **3. Analysis & Verification** | **Deekshith R** | Citation and evidence verification, contradiction detection, confidence scoring | Completed |
| **4. UI & Report Generation** | **Pranav Singh** | Flutter UI, desktop interface, multi-format report exporter (MD/HTML/PDF) | Completed |

---

## Architecture Overview

```
User / UI Input
      │
      ▼
Research Planner (core/planner.py)
  ├── Decomposes topic into targeted subtasks
  └── Selects tools based on execution mode
      │
      ▼
Autonomous Agent Loop (core/agent.py)
  ├── Tool Execution: local SearXNG web + arXiv & Crossref search (src/research_tools/)
  ├── Deep PDF Text Extraction with page numbers
  ├── Autonomous Self-Correction: Query reformulation & retry on failure
  └── Local PDF Indexer
      │
      ▼
Evidence & Claim Verification (core/verification.py)
  ├── Filters academic sources by title/abstract relevance before evidence collection
  ├── Resolves assertions against retrieved evidence excerpts after checking source relevance
  ├── Verifies citation page numbers and DOIs
  └── Flags contradiction terms and adjusts confidence scores
      │
      ▼
Report Generation & Interface (core/report_generator.py, ui/, flutter_ui/)
  ├── Executive Summary & Key Findings
  ├── Claim Assessment (Textually Supported · Possible Conflict · Insufficient Evidence)
  └── Multi-Format Export: Markdown (.md), HTML (.html), PDF (.pdf)
```

---

## Quick Start

### 1. Prerequisites and Setup
The package metadata supports Python 3.10+, but the checked-in reproducible development and desktop-build locks target Python 3.13. Use Python 3.13 for locked installs.

```bash
# Use Python 3.13 for the checked-in cross-platform dependency locks
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip==26.3
python -m pip install --require-hashes -r requirements-dev.lock
python -m pip install --no-deps --no-build-isolation -e .
```

### 2. Launch the standalone desktop application (recommended)

Run the native Flutter desktop application from the project:

```bash
cd flutter_ui
flutter pub get
flutter run -d macos
```

The app starts and supervises its local Python backend itself. On launch it checks Ollama, an approved compatible local AI model and SearXNG; missing components require explicit user approval or an official installer handoff before the workspace opens. The native Flutter shell then displays the original `ui/index.html` interface inside an embedded WebView, preserving the existing HTML/CSS/JavaScript design without requiring Chrome or Safari. Native file pickers handle PDF uploads and report-save dialogs, while the page continues to use its existing local `/api/...` routes.

For a packaged build, extract the macOS release ZIP and open `ai_research_assistant.app` directly.

### Optional: browser-based development and QA interface

The same original HTML interface is also available as a browser-based development/QA route:

```bash
python main.py --serve --port 8000
```

Then open `http://127.0.0.1:8000/dev` in a browser. The API root (`http://127.0.0.1:8000/`) shows an informational page. This route serves the same source page that the standalone desktop app embeds inside its WebView; it is useful for development and browser QA.

### 3. Local general web search (desktop prerequisite)

The desktop first-launch setup checks whether SearXNG is already installed and
healthy. If it is missing, the setup screen asks for explicit approval before
downloading the pinned source and dependencies. Existing installations are
reused. The browser QA interface retains its Settings → SearXNG service manager.

The CLI and API can still run academic or Offline research without SearXNG;
the desktop workspace requires the local SearXNG component before opening.

Online Mode uses a local SearXNG instance for general web search alongside
arXiv and Crossref. After approval in either interface, the app downloads the
pinned source and Python dependencies into the current user's application-data
folder, creates a private environment and starts the search service on
`127.0.0.1:18888`. No Docker, administrator permissions, system service or
hosted search instance is used.

Online search requires internet access because SearXNG queries external search
engines. It remains local software; private PDFs and research history are not
sent to SearXNG. The native Waitress hosting path is experimental; physical
Windows and Linux verification is still required. See
[`docs/SEARXNG_LOCAL_RUNTIME.md`](docs/SEARXNG_LOCAL_RUNTIME.md).

For local development, you can optionally override the loopback port with
`SEARXNG_BASE_URL=http://127.0.0.1:18888`. Remote endpoints are rejected.

### 4. Configure the local AI model

The desktop first-launch setup checks Ollama and an installed approved model.
If Ollama is missing, it opens the official installer for you to install; if an
approved compatible model is missing, the app asks before downloading it.
Existing Ollama installations and models are reused.

For manual setup, install and start Ollama, then ensure the configured model is available:

    ollama serve
    ollama pull qwen3.5:2b

The default is qwen3.5:2b, which is the recommended starting model for the Standard 16 GB hardware profile. Larger catalogue models remain available when the device assessment confirms sufficient resources; benchmark them before relying on their performance. Override the default with OLLAMA_MODEL, or set OLLAMA_BASE_URL, OLLAMA_TIMEOUT_SEC (default 180 seconds), and OLLAMA_NUM_PREDICT (default 1,024 tokens) when needed. Ollama is local; the application does not send private offline PDFs to a hosted model.

### Local semantic retrieval for private PDFs

Offline PDF search uses local vector embeddings when the configured embedding
model is installed. The default is the compact `all-minilm` model:

```bash
ollama pull all-minilm
```

This is a one-time, user-initiated model download; the application never pulls
it automatically. After installation, restart the app so it can detect the
model. PDF passages and research queries are embedded by the local Ollama
service, and passages are ranked by cosine similarity while retaining their
original page citations. Set `OLLAMA_EMBEDDING_MODEL` to use another compatible
local Ollama embedding model. Until an embedding model is available, the app
continues to use its exact-term keyword fallback and reports that retrieval
mode in the PDF indexing result.

### 5. Run the macOS Flutter desktop application

    cd flutter_ui
    flutter pub get
    flutter run -d macos

The Flutter project includes macOS, Windows, Linux and Android platform scaffolding. The Android
platform folder is a client scaffold only; the Android simulation mode and
native on-device inference bridge are not part of the application. On desktop,
Flutter provides the native application shell and first-launch setup, while the
original HTML/CSS/JavaScript workspace is rendered inside an embedded WebView.
The `/dev` route serves the same page for browser-based QA.

### 6. Build a downloadable desktop package

Run this on the target operating system. Build the Windows app on Windows, the
Linux app on Linux, and the macOS app on macOS; these native builds are not
cross-compiled from one machine.

```bash
python -m pip install --upgrade pip==26.3
python -m pip install --require-hashes -r requirements-dev.lock
python -m pip install --require-hashes -r requirements-build.lock
python -m pip install --no-deps --no-build-isolation -e .
python scripts/build_desktop.py
```

The output is written to `dist/releases/`. Each archive is checked for its required app/backend/Python files and receives a sibling `.manifest.json` containing its SHA-256 digest. The package contains the Flutter
application, its local Python backend and a standalone Python runtime for the
user-approved SearXNG installer. Ollama and large model weights are not bundled;
each user's local Ollama installation/model store is detected or installed
through the user-controlled local runtime flow. Research files and history stay
in the user's application-data folder.

For macOS, the build creates a native-architecture ZIP such as
`AI-Research-Assistant-macos-arm64.zip` (Apple Silicon) or
`AI-Research-Assistant-macos-x86_64.zip` (Intel). The macOS Flutter launcher is thinned to the same architecture as its bundled backend and Python bootstrap. The app uses the unique bundle identifier
`io.github.krish29rj.aiResearchAssistant`. The current test package is ad-hoc
signed only and is not notarized; a Developer ID signature and Apple
notarization are still required before unrestricted public distribution.

Windows ZIP users must install the Microsoft Visual C++ v14 Redistributable (x64) first. Linux users need GTK 3 and the system libraries documented in the packaging guide. See [`docs/DESKTOP_PACKAGING.md`](docs/DESKTOP_PACKAGING.md).

### 7. Run Autonomous Research via CLI
```bash
# Online research with automatic PDF extraction and export
python main.py -q "Attention is all you need" -m online \
  --export-md examples/outputs/attention_report.md \
  --export-html examples/outputs/attention_report.html \
  --export-pdf examples/outputs/attention_report.pdf

# Offline research using a local PDF document
python main.py -q "Solar energy" -m offline_mac --pdf examples/sample.pdf \
  --export-pdf examples/outputs/solar_report.pdf

# Hybrid research: approve the external academic-search terms for this run
python main.py -q "Compare this paper with current methods" -m hybrid \
  --pdf examples/sample.pdf --approve-hybrid-external-search
```

Interactive CLI runs ask for approval before Hybrid research. The flag is
intended for non-interactive use after reviewing the privacy disclosure.

### 8. Run Automated Test Suite
```bash
pytest -v
```
The current suite includes Python API, history, verification, and research-tool tests plus Flutter widget/model tests. From flutter_ui, also run flutter analyze and flutter test. Passing automated checks does not replace manual review of source passages.

---

## Directory Structure

```text
├── api/
│   └── server.py              # FastAPI backend endpoints (CORS, research run, exports)
├── core/
│   ├── searxng_runtime/       # Local, loopback-only SearXNG install and process manager
│   ├── ollama_runtime/        # Local Ollama lifecycle and approved model downloads
│   ├── device_assessment/     # Hardware scan, compatibility and model recommendations
│   ├── runtime/               # Backend process/data path helpers
│   ├── agent.py               # Autonomous research agent and retry loop
│   ├── research_history.py   # Local SQLite storage for completed research reports
│   ├── offline_analyzer.py    # Local PDF semantic retrieval with keyword fallback and page references
│   ├── ollama_client.py       # Local Ollama client with heuristic fallback
│   ├── planner.py             # Query decomposition and document-grounded Hybrid planning
│   ├── relevance.py           # Topic extraction, query normalization and academic-source filtering
│   ├── report_generator.py    # Multi-format report exporter (MD, HTML, PDF)
│   ├── schemas.py             # Pydantic data models (ResearchReport, Claim, Evidence)
│   └── verification.py        # Claim verification and contradiction detector
├── flutter_ui/                # macOS, Windows, Linux and Android Flutter client scaffolding
│   ├── lib/
│   │   ├── main.dart
│   │   ├── models/            # Dart representations of ResearchReport and Claims
│   │   ├── screens/           # Home, Results, and Progress screens
│   │   └── services/          # HTTP API client and PDF upload/export
│   └── pubspec.yaml
├── ui/
│   └── index.html             # Self-contained zero-dependency desktop web interface
├── src/research_tools/        # Local SearXNG, arXiv, Crossref, and PDF text extraction tools
├── tests/                     # Python regression and integration tests
└── docs/                      # Handover, local runtime, installer and evaluation notes
```

---

## Evaluation & Viva Preparation

- **How does general web search work?**
  Online Mode adds one general-web search task through the per-user local SearXNG service alongside academic subtasks. Web snippets retain page URLs and are filtered separately from scholarly records. SearXNG must be installed and running locally; without it, the agent records that web search is unavailable and continues academic retrieval.
- **Why an agent instead of a fixed script?**
  A script executes a predetermined pipeline. The autonomous agent evaluates intermediate tool results; if a search yields zero papers or encounters an HTTP error, it autonomously reformulates search terms and switches data providers up to the task retry bound.
- **How are sources and claims checked?**
  Academic sources must first pass a separate title/abstract relevance gate against the normalized topic. Claims are then checked for cited-source relevance, citation validity, text overlap, synthetic-demo markers, and basic negation/polarity. Textually supported is a heuristic text-support result, not peer review or proof of scientific truth. Crossref records can be books or chapters; a DOI alone does not prove peer review.
- **How does Hybrid comparison work?**
  Hybrid Mode retrieves local PDF passages and searches arXiv/Crossref for related academic work. Before each run, the app asks permission to send search terms from the question and, when needed, a short document-derived topic to those providers. The PDF file, full text and local evidence passages stay on this device. When the local model is available, it is instructed to compare local and external evidence, and each finding must cite evidence IDs. If the local model is unavailable, the report explicitly labels the output as extractive rather than claiming a completed comparison.
- **How does offline mode work?**
  The offline engine parses PDFs on this device into sentence-aware, character-offset chunks and physical page numbers using pypdf. It retrieves passages through local query-term scoring, filters publisher reuse notices and requires no internet or cloud dependency.

## Troubleshooting

- **`Local SearXNG is unavailable` in Online Mode**:
  SearXNG is optional. Either click **Install SearXNG locally** / **Enable & Start SearXNG** in the UI (or Device Compatibility screen), or disable SearXNG so Online Mode queries arXiv and Crossref directly without web search errors.
- **`Model '...' is not installed in Ollama`**:
  Run `ollama list` to check installed models, or open **Device Compatibility** in the Flutter app to download a compatible model. Leave the model dropdown on **Automatic** to fall back cleanly to extractive mode if no model is installed.
- **`Ollama is not reachable on localhost:11434`**:
  Start the local daemon with `ollama serve` (or launch the Ollama desktop app). Research and verification continue working using extractive synthesis when Ollama is stopped.
- **`arXiv` or `Crossref` timeout / rate limit**:
  The backend automatically paces requests (3.1s for arXiv, 1.0s for Crossref) and retries with broadened terms. Check internet connectivity if all academic retries fail.
- **PDF upload rejected (`HTTP 400` or `413`)**:
  Ensure the file has a valid `%PDF-` header and is under the 50 MB default limit (`MAX_PDF_UPLOAD_BYTES`). Scanned image-only PDFs without embedded text require OCR prior to upload.
- **macOS Gatekeeper warning on local test packages**:
  Local packages built without an Apple Developer ID are ad-hoc signed. Right-click the `.app` and choose **Open**, or sign and notarize with `APPLE_SIGNING_IDENTITY` and `APPLE_NOTARY_PROFILE`.
