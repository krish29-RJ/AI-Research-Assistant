# Shivansh Goel - Handover to Deekshith R & Pranav Singh

**Stage**: Second (Agent Logic & Backend)  
**Assigned Period**: November 22–24  
**Status**: Completed & Verified  

---

## 1. Scope Delivered

1. **Received and Integrated Ripunjay's Research Module**:
   - Integrated `ResearchClient`, `extract_pdf`, and underlying arXiv / Crossref tools into the backend orchestrator.
   - Retained all provenance locators: `paper_id`, `doi`, `page_number`, `page_label`, and chunk offsets.

2. **Ollama & Local AI Model Connection (`core/ollama_client.py`)**:
   - Native HTTP client for local Ollama daemon (`http://localhost:11434`), supporting local models (e.g. `llama3.2`, `mistral`, `deepseek-r1`, `qwen2.5`, `phi-3`).
   - Automated health monitoring (`/api/tags`), model detection, and low-temperature JSON structured response extraction.
   - Fault-tolerant fallback heuristic engine allowing continuous backend operation even when the Ollama daemon is offline or cold-starting.

3. **Research Planning & Orchestration (`core/planner.py`)**:
   - Query analysis and intelligent task decomposition into 2 to 4 complementary sub-tasks (`SubTask`).
   - Mode-specific planning strategies:
     - `online`: Distributes query aspects across arXiv preprints, Crossref peer-reviewed journals, and deep PDF extraction.
     - `offline_mac`: Plans document ingestion, structure indexation, and section retrieval for local Mac PDFs.
     - `android_device`: Allocates on-device NPU SLM tasks.
     - `hybrid`: Correlates local documents with global scientific publications.

4. **Autonomous Decision & Retry Process (`core/agent.py`)**:
   - Autonomous tool selection and invocation loop.
   - Result sufficiency evaluation: checks `ToolResult.status` (`ok`, `partial`, `empty`, `error`).
   - Self-correction retry loop: reformulates restrictive search terms, modifies provider sources, and retries up to task retry bounds (`max_retries`).
   - Deep PDF text extraction: autonomously selects top-ranked open-access papers and extracts full page chunks.
   - Execution trace logging (`ExecutionLog`): records all planning actions, tool inputs, retry triggers, and completions.

5. **Mac Offline PDF Analysis (`core/offline_analyzer.py`)**:
   - 100% offline document ingestion and page-by-page indexation on macOS using `extract_pdf`.
   - BM25 and keyword/term scoring over extracted page chunks.
   - Exact page citation metadata (`page_number`, `page_label`, character offsets).

6. **Android On-Device AI Integration Prototype (`core/android_bridge.py`)**:
   - Edge bridge modeling Android NPU / GPU execution (e.g., MediaPipe LLM Inference / ExecuTorch with INT4 quantized models like Gemma 2B).
   - Low-latency simulated mobile inference pipeline.
   - Flutter Platform Channel contract generator (`com.research.agent/ai` -> `runOnDeviceLLM`).

7. **FastAPI Server for UI Integration (`api/server.py`)**:
   - REST endpoints ready for Pranav's Flutter desktop/mobile application with CORS enabled.

8. **Test Suite & Verification**:
   - 56 passing automated tests covering tools, agent orchestration, offline PDF analysis, Android bridge, and REST API.

---

## 2. Handover to Deekshith R (Analysis & Verification)

Your phase (November 25–27) involves claim verification, conflict detection, and citation checking.

### The Handover Contract: `ResearchReport`
Every research run returns a structured `ResearchReport` (`core/schemas.py`). The key structures you will consume:

```python
class Claim(BaseModel):
    claim_id: str                          # e.g., "claim_1"
    statement: str                         # Stated assertion synthesized from evidence
    evidence_ids: List[str]                # IDs of supporting Evidence objects in evidence_pool
    confidence: float                      # 0.0 to 1.0 initial confidence
    verification_status: str               # Initially "unverified". You will update this to:
                                           # "verified", "conflicting", "insufficient", or "unverified"

class Evidence(BaseModel):
    id: str                                # Matches items in Claim.evidence_ids
    source_title: str                      # Document or Paper title
    source_type: str                       # "arxiv", "crossref", "local_pdf", "deep_pdf_chunk", "android_device"
    citation: str                          # Formatted citation (e.g. "sample.pdf, Page 2", "arXiv: 2105.02723v1")
    excerpt: str                           # Exact text passage retrieved from the paper
    page_number: Optional[int]             # Physical 1-based page number (for PDFs)
    page_label: Optional[str]              # Printed page label
    url: Optional[str]                     # Link to paper or PDF
    doi: Optional[str]                     # DOI string
    relevance_score: float                 # Calculated keyword/relevance match
```

### Steps for Deekshith:
1. Inspect `report.claims`: Read each claim statement and resolve its `evidence_ids` against `report.evidence_pool`.
2. Check whether the evidence excerpt logically supports the claim statement.
3. If an evidence excerpt contradicts another or the claim lacks evidence, mark `verification_status="conflicting"` or `"insufficient"`.
4. Verify physical page citations using `evidence.page_number` and `evidence.page_label` against `extract_pdf` or the local document.

---

## 3. Handover to Pranav Singh (UI & Report Generation)

Your phase (November 28–30) builds the Flutter desktop and mobile interface.

### Running the Backend Server
Start the backend API server from this folder:
```bash
./venv/bin/python main.py --serve --port 8000
```

### API Endpoints for Flutter
| Endpoint | Method | Purpose | Flutter Usage |
|---|---|---|---|
| `/api/health` | GET | System status | Check backend, Ollama, and Android readiness |
| `/api/research/plan` | POST | Preview research plan | Display sub-tasks in progress dialog |
| `/api/research/run` | POST | Full autonomous execution | Main "Run Research" action |
| `/api/research/upload-pdf` | POST (multipart) | Upload local Mac PDF | PDF upload screen for offline mode |
| `/api/android/device` | GET | Edge hardware specs | Display Android on-device model status |
| `/api/android/inference` | POST | On-device inference | Dispatch mobile SLM query |

### Flutter Platform Channel Integration
For Android on-device execution, use the MethodChannel contract defined in `core/android_bridge.py`:
```dart
const platform = MethodChannel('com.research.agent/ai');
final String result = await platform.invokeMethod('runOnDeviceLLM', {
  'prompt': query,
  'model': 'gemma-2b-it-gpu-int4.bin',
  'maxTokens': 512,
  'temperature': 0.2,
});
```

---

## 4. Acceptance Demonstration

Run the automated test suite:
```bash
./venv/bin/python -m pytest -v
# Output: 56 passed in ~6.7s
```

Run CLI Demonstrations:
1. **Mac Offline Mode**:
   ```bash
   ./venv/bin/python main.py -q "Solar energy" -m offline_mac --pdf examples/sample.pdf
   ```
2. **Android On-Device Prototype Mode**:
   ```bash
   ./venv/bin/python main.py -q "Edge neural inference" -m android_device
   ```
3. **Online Autonomous Research Mode**:
   ```bash
   ./venv/bin/python main.py -q "attention is all you need" -m online --output examples/outputs/shivansh_backend_report.json
   ```
