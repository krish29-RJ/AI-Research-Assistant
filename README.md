# Autonomous AI Research Assistant

An autonomous multi-stage research agent for academic paper retrieval, evidence verification, and structured report generation. Built for the Agentic AI Course Project (AI-IA).

## Team Members & Responsibilities

| Stage | Owner | Responsibilities | Status |
| :--- | :--- | :--- | :--- |
| **1. Research & Tool Integration** | **Ripunjay Roshan** | arXiv & Crossref APIs, page-aware PDF extraction, failure handling | Completed |
| **2. Agent Logic & Backend** | **Shivansh Goel** | Planning orchestrator, local Ollama client, autonomous retry loop, edge bridge | Completed |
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
  ├── Tool Execution: arXiv & Crossref search (src/research_tools/)
  ├── Deep PDF Text Extraction with page numbers
  ├── Autonomous Self-Correction: Query reformulation & retry on failure
  └── Mac Offline BM25 Indexer / Android On-Device Bridge
      │
      ▼
Evidence & Claim Verification (core/verification.py)
  ├── Resolves assertions against retrieved evidence excerpts
  ├── Verifies citation page numbers and DOIs
  └── Flags contradiction terms and adjusts confidence scores
      │
      ▼
Report Generation & Interface (core/report_generator.py, ui/, flutter_ui/)
  ├── Executive Summary & Key Findings
  ├── Verified Claims Table (Verified / Conflicting / Insufficient)
  └── Multi-Format Export: Markdown (.md), HTML (.html), PDF (.pdf)
```

---

## Quick Start

### 1. Prerequisites and Setup
Python 3.10 or newer is required.

```bash
# Set up virtual environment and install dependencies
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
```

### 2. Launch the Desktop User Interface
Start the backend server:
```bash
python main.py --serve --port 8000
```
Open `http://127.0.0.1:8000` in your web browser. The interface allows you to:
- Select between **Online**, **Offline Mac**, **Android On-Device**, and **Hybrid** modes.
- Enter research topics or upload local PDF documents.
- Preview decomposed subtasks before running.
- Inspect real-time execution traces, findings, and verified claims.
- Download reports directly in Markdown, HTML, or PDF format.

### 3. Run Autonomous Research via CLI
```bash
# Online research with automatic PDF extraction and export
python main.py -q "Attention is all you need" -m online \
  --export-md examples/outputs/attention_report.md \
  --export-html examples/outputs/attention_report.html \
  --export-pdf examples/outputs/attention_report.pdf

# 100% Offline Mac research using a local PDF document
python main.py -q "Solar energy" -m offline_mac --pdf examples/sample.pdf \
  --export-pdf examples/outputs/solar_report.pdf

# Android on-device edge simulation
python main.py -q "Edge neural inference" -m android_device
```

### 4. Run Automated Test Suite
```bash
pytest -v
```
All 66 tests verify tool integrations, backend planning, autonomous retries, claim verification, and report generators.

---

## Directory Structure

```text
├── api/
│   └── server.py              # FastAPI backend endpoints (CORS, research run, exports)
├── core/
│   ├── agent.py               # Autonomous research agent and retry loop
│   ├── android_bridge.py      # Android edge prototype and MethodChannel contract
│   ├── offline_analyzer.py    # Local PDF BM25 indexing with page references
│   ├── ollama_client.py       # Local Ollama client with heuristic fallback
│   ├── planner.py             # Query decomposition and subtask formulation
│   ├── report_generator.py    # Multi-format report exporter (MD, HTML, PDF)
│   ├── schemas.py             # Pydantic data models (ResearchReport, Claim, Evidence)
│   └── verification.py        # Claim verification and contradiction detector
├── flutter_ui/                # Cross-platform Flutter client codebase
│   ├── lib/
│   │   ├── main.dart
│   │   ├── models/            # Dart representations of ResearchReport and Claims
│   │   ├── screens/           # Home, Results, and Progress screens
│   │   └── services/          # HTTP API client and Android MethodChannel
│   └── pubspec.yaml
├── ui/
│   └── index.html             # Self-contained zero-dependency desktop web interface
├── src/research_tools/        # arXiv, Crossref, and PDF text extraction tools
├── tests/                     # 66 automated test cases
└── docs/                      # Handover specifications and evaluation notes
```

---

## Evaluation & Viva Preparation

- **Why an agent instead of a fixed script?**  
  A script executes a predetermined pipeline. The autonomous agent evaluates intermediate tool results; if a search yields zero papers or encounters an HTTP error, it autonomously reformulates search terms and switches data providers up to the task retry bound.
- **How are claims verified?**  
  Synthesized assertions are cross-referenced with exact evidence passages. Physical page numbers on PDFs are validated, and excerpt text is analyzed for contradiction markers (`contradicts`, `fails to replicate`, `in contrast`). Unsubstantiated claims are marked as `insufficient`.
- **How does offline mode work?**  
  The offline macOS engine parses local PDFs directly into character-offset chunks and physical page numbers using `pypdf`, indexable via BM25 scoring with zero internet or cloud dependencies.
