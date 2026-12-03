# Autonomous Research Assistant

A local-first research assistant for academic literature retrieval (arXiv, Crossref), local web search (SearXNG), private PDF analysis, evidence-linked claim checking, and structured report export (Markdown, HTML, PDF). Built for the Agentic Course Project.

---

## Team Members & Responsibilities

| Stage | Owner | Responsibilities | Status |
| :--- | :--- | :--- | :--- |
| **1. Research & Tool Integration** | **Ripunjay Roshan** | arXiv & Crossref APIs, page-aware PDF extraction, failure handling | Completed |
| **2. Agent Logic & Backend** | **Shivansh Goel** | Planning orchestrator, local Ollama client, retry loop, runtime managers | Completed |
| **3. Analysis & Verification** | **Deekshith R** | Citation and evidence verification, contradiction detection, relevance filtering | Completed |
| **4. UI & Report Generation** | **Pranav Singh** | Flutter desktop UI, embedded web UI, multi-format report exporter (MD/HTML/PDF) | Completed |

---

## Architecture Overview

```text
User / Desktop UI (Flutter or Browser UI)
      │
      ▼
Research Planner (core/planner.py)
  ├── Decomposes topic into subtasks matching configured research depth
  └── Selects tools based on mode (Online, Offline, Hybrid) and SearXNG toggle
      │
      ▼
Research Agent Loop (core/agent.py)
  ├── Tool Execution: local SearXNG web + arXiv & Crossref search (src/research_tools/)
  ├── Deep PDF Text Extraction with physical page numbers
  ├── Query Reformulation & Retry on empty, failed, or irrelevant search results
  └── Offline PDF Indexer with morphological stem and concept matching
      │
      ▼
Evidence & Claim Verification (core/verification.py)
  ├── Filters academic sources by title/abstract relevance before evidence collection
  ├── Verifies every cited evidence ID, physical PDF page number, and DOI/URL
  └── Checks lexical support and polarity conflicts
      │
      ▼
Report Generation & Export (core/report_generator.py, ui/, flutter_ui/)
  ├── Coherent evidence-grounded summary & key findings
  ├── Claim Assessment (Textually Supported · Possible Conflict · Insufficient Evidence)
  └── Paginated PDF, accessible HTML, and Markdown exports
```

---

## Dependencies & System Requirements

### Software Dependencies
- **Python 3.10 – 3.13** (Python 3.12+ recommended; Python 3.13.18 is used for packaged builds)
- **Python packages** (installed automatically via `pip install -e '.[dev]'`):
  - Core: `requests`, `pypdf`, `pydantic`, `fastapi`, `uvicorn`, `python-multipart`, `psutil`
  - Testing & PDF export: `pytest`, `reportlab`, `httpx`
- **Flutter SDK 3.50.1 (stable)** (only required if running or building the native desktop UI from source)
- **Optional Local LLM**: [Ollama](https://ollama.com/download)
- **Platform build tools** (for native desktop packaging only):
  - **macOS**: Xcode + CocoaPods
  - **Windows**: Visual Studio 2022 (Desktop development with C++ workload) and Microsoft Visual C++ v14 Redistributable (x64)
  - **Linux**: `clang`, `cmake`, `ninja-build`, `pkg-config`, `libgtk-3-dev`, `libstdc++-12-dev`

### Model Hardware Requirements (Optional Local Ollama)
The application operates cleanly in **extractive mode** even when Ollama is not installed. If you enable local model synthesis via Ollama, choose a model that fits your device memory and free disk space:

| Model Tag | Parameters | Approx. Download | Minimum Available RAM | Minimum Free Disk | Hardware Profile |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `qwen3.5:0.8b` | 0.8B | 1.2 – 1.3 GB | 1.8 GB | 4.0 GB | Ultra Low (4–8 GB RAM) |
| `qwen3.5:2b` | 2B | 2.7 – 3.1 GB | 4.5 GB | 6.0 GB | Entry (8–16 GB RAM) |
| `qwen3.5:4b` | 4B | 3.3 – 4.0 GB | 7.0 GB | 7.0 GB | Standard (16–32 GB RAM) |
| `qwen3.5:9b` | 9B | 6.6 – 7.6 GB | 12.0 GB | 10.0 GB | High Performance (32+ GB RAM) |

---

## Installation & Quick Start

### 1. Clone and Install Python Environment
```bash
git clone https://github.com/krish29-RJ/AI-Research-Assistant.git
cd AI-Research-Assistant
python3 -m venv .venv
source .venv/bin/activate   # On Windows: .venv\Scripts\activate
pip install -e '.[dev]'
```

### 2. Optional: Set Up Local Ollama
1. Install Ollama from [https://ollama.com/download](https://ollama.com/download).
2. Start the local Ollama daemon and pull a model matching your hardware:
   ```bash
   ollama serve
   ollama pull qwen3.5:2b   # Or qwen3.5:9b on 32GB+ machines
   ```
3. Optional environment overrides:
   - `OLLAMA_BASE_URL` (default `http://localhost:11434`, loopback only)
   - `OLLAMA_MODEL` (default `qwen3.5:9b`; you can also choose any installed model from the UI dropdown)
   - `OLLAMA_TIMEOUT_SEC` (default `180`)
   - `OLLAMA_NUM_PREDICT` (default `1024`)

### 3. Launch the Embedded Browser Interface (Fastest Start)
```bash
python main.py --serve --port 8000
```
Open `http://127.0.0.1:8000` in your browser. From here you can:
- Choose **Online**, **Offline**, or **Hybrid** mode.
- Set **Research Depth** (2, 3, or 4 subtasks) — Plan Preview matches this depth.
- Select any **installed** Ollama model (or leave on Automatic / extractive fallback).
- Upload local PDFs (stored privately with `0600` owner-only permissions on macOS/Linux).
- Enable, disable, or install local SearXNG web search.
- Export reports in Markdown (`.md`), HTML (`.html`), or PDF (`.pdf`).

### 4. Launch the Native Flutter Desktop App
```bash
cd flutter_ui
flutter pub get
flutter run -d macos   # Or -d windows / -d linux
```
The desktop launcher automatically starts and stops the bundled/local Python backend sidecar when the window opens and closes.

### 5. Run Research from the Command Line
```bash
# Online research with automatic PDF extraction and export
python main.py -q "Attention is all you need" -m online \
  --export-md examples/outputs/attention_report.md \
  --export-html examples/outputs/attention_report.html \
  --export-pdf examples/outputs/attention_report.pdf

# Offline research on a local PDF
python main.py -q "Solar energy" -m offline_mac --pdf examples/sample.pdf \
  --export-pdf examples/outputs/solar_report.pdf
```

### 6. Build a Native Desktop Package
Run on the target OS (native builds are not cross-compiled):
```bash
python -m pip install -e '.[dev]'
python -m pip install -r requirements-build.lock
python scripts/build_desktop.py
```
Archives and SHA-256 manifests are written to `dist/releases/`. For macOS public distribution, set `APPLE_SIGNING_IDENTITY` and `APPLE_NOTARY_PROFILE` before running `build_desktop.py`. See [`docs/DESKTOP_PACKAGING.md`](docs/DESKTOP_PACKAGING.md).

---

## Running Tests

```bash
# Python backend, verification, PDF, and API regression tests
pytest -v

# Flutter formatting, static analysis, and widget/unit tests
cd flutter_ui
dart format --output=none --set-exit-if-changed lib test
flutter analyze
flutter test
```

---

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
