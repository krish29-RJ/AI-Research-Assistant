"""
FastAPI Server for AI Research Assistant Backend.
Exposes endpoints for Pranav's Flutter UI and Deekshith's verification pipeline.
"""

import asyncio
from contextlib import asynccontextmanager
import logging
import os
import uuid
from pathlib import Path
from threading import Lock
from typing import Optional, List
from fastapi import FastAPI, UploadFile, File, HTTPException, Query
from fastapi.responses import Response, FileResponse, HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from core.schemas import ResearchMode, ResearchReport, SubTask
from core.agent import AutonomousResearchAgent
from core.ollama_client import OllamaClient
from core.report_generator import ReportGenerator
from core.research_history import ResearchHistoryStore
from core.runtime.paths import PROJECT_ROOT, get_data_dir
from research_tools.paths import restrict_private_permissions
from core.ollama_runtime.manager import OllamaRuntimeError, OllamaRuntimeManager
from core.ollama_runtime.model_manager import ModelDownloadError, OllamaModelManager
from core.searxng_runtime.manager import SearXNGError, SearXNGRuntimeManager
from research_tools.client import ResearchClient
from core.device_assessment.service import collect_device_assessment
from core.device_assessment.benchmark import (
    ModelNotInstalledError, benchmark_local_model,
)
from core.device_assessment.ollama_probe import OllamaProbeError

logger = logging.getLogger(__name__)

ollama_runtime = OllamaRuntimeManager()
ollama_model_manager = OllamaModelManager()
searxng_runtime = SearXNGRuntimeManager()


@asynccontextmanager
async def app_lifespan(_app: FastAPI):
    """Release only child services owned by this backend process."""
    # Start only a previously installed per-user SearXNG component. Never
    # install it, bind a network interface, or contact a hosted instance here.
    try:
        searx_status = searxng_runtime.status()
        if searx_status.get("installed") and searx_status.get("enabled", True):
            try:
                searxng_runtime.start()
            except SearXNGError as exc:
                # Research API remains available for academic and offline work,
                # but keep a diagnostic so an auto-start failure is visible.
                logger.warning("Installed local SearXNG could not auto-start: %s", exc)
        yield
    finally:
        searxng_runtime.shutdown()
        ollama_model_manager.shutdown()
        ollama_runtime.shutdown()


app = FastAPI(
    title="AI Research Assistant - Backend API",
    version="1.0.0",
    description="Agent Logic & Backend Stage (Shivansh Goel)",
    lifespan=app_lifespan,
)

# Enable CORS for Flutter Desktop and Web clients
_allowed_origins = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ALLOW_ORIGINS",
        "http://127.0.0.1:8000,http://localhost:8000,http://127.0.0.1:3000,http://localhost:3000",
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)

agent = AutonomousResearchAgent(
    research_client=ResearchClient(searxng_base_url=searxng_runtime.base_url)
)
# AutonomousResearchAgent stores per-run state (trace, topic, evidence index).
# Serialize run requests so concurrent users cannot overwrite that state.
_research_run_lock = Lock()
ollama = OllamaClient()
history_store = ResearchHistoryStore()
DATA_DIR = get_data_dir()
UPLOAD_DIR = DATA_DIR / "uploads"
EXPORT_DIR = DATA_DIR / "exports"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
EXPORT_DIR.mkdir(parents=True, exist_ok=True)
restrict_private_permissions(DATA_DIR, is_dir=True)
restrict_private_permissions(UPLOAD_DIR, is_dir=True)
restrict_private_permissions(EXPORT_DIR, is_dir=True)


class PlanRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    mode: ResearchMode = ResearchMode.ONLINE
    local_pdf_path: Optional[str] = None
    max_subtasks: int = Field(default=3, ge=1, le=10)


class RunResearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    mode: ResearchMode = ResearchMode.ONLINE
    local_pdf_path: Optional[str] = None
    max_subtasks: int = Field(default=3, ge=1, le=10)
    auto_extract_top_pdf: bool = True
    model: Optional[str] = Field(default=None, max_length=160)


class SearXNGSettingsRequest(BaseModel):
    enabled: bool


class ExportReportRequest(BaseModel):
    report: ResearchReport
    format: str = "markdown"  # "markdown", "html", "pdf"


class DeviceBenchmarkRequest(BaseModel):
    model: str = Field(min_length=1, max_length=160)
    num_predict: int = Field(default=32, ge=8, le=64)


class ModelPullRequest(BaseModel):
    model: str = Field(min_length=1, max_length=160)
    approved: bool = False


class SearXNGInstallRequest(BaseModel):
    approved: bool = False


@app.get("/", response_class=HTMLResponse)
def serve_ui():
    """Serve the desktop research assistant user interface."""
    ui_path = PROJECT_ROOT / "ui" / "index.html"
    if ui_path.is_file():
        with ui_path.open("r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read())
    return HTMLResponse(content="<h3>Desktop UI not found.</h3>", status_code=404)


@app.get("/api/device-assessment")
def get_device_assessment():
    """Collect local hardware details and inspect local Ollama without changing state."""
    return collect_device_assessment()


@app.post("/api/device-assessment/benchmark")
def run_device_model_benchmark(req: DeviceBenchmarkRequest):
    """Run a small inference benchmark on an already-installed local model."""
    try:
        return benchmark_local_model(req.model, req.num_predict)
    except ModelNotInstalledError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OllamaProbeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/runtime/ollama")
def get_ollama_runtime_status():
    """Inspect the local Ollama install and service without starting it."""
    try:
        return ollama_runtime.status()
    except OllamaRuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/runtime/ollama/start")
def start_ollama_runtime():
    """Reuse or start Ollama locally. Does not install or download anything."""
    try:
        return ollama_runtime.start()
    except OllamaRuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/api/runtime/ollama/stop")
def stop_ollama_runtime():
    """Stop only an Ollama process that this app started itself."""
    try:
        return ollama_runtime.stop()
    except OllamaRuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/runtime/models")
def get_local_model_catalogue():
    """List approved model choices, installed models, and local storage status."""
    try:
        return ollama_model_manager.catalogue()
    except ModelDownloadError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/api/runtime/models/pull")
def start_local_model_pull(req: ModelPullRequest):
    """Start an explicitly approved download through the local Ollama daemon."""
    if req.approved is not True:
        raise HTTPException(status_code=400, detail="Explicit user approval is required before downloading a model.")
    try:
        return ollama_model_manager.start_pull(req.model, approved=req.approved)
    except ModelDownloadError as exc:
        message = str(exc)
        status_code = (
            409 if "already in progress" in message
            else 400 if any(term in message for term in (
                "catalogue", "approval", "Not enough free disk", "does not currently meet the memory requirements"
            ))
            else 503
        )
        raise HTTPException(status_code=status_code, detail=message) from exc


@app.get("/api/runtime/models/pull/current")
def get_current_model_pull():
    return ollama_model_manager.current_job()


@app.get("/api/runtime/models/pull/{job_id}")
def get_local_model_pull_status(job_id: str):
    try:
        return ollama_model_manager.job_status(job_id)
    except ModelDownloadError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/runtime/models/pull/{job_id}/cancel")
def cancel_local_model_pull(job_id: str):
    try:
        return ollama_model_manager.cancel(job_id)
    except ModelDownloadError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/runtime/searxng")
def get_searxng_runtime_status():
    """Inspect this user's local SearXNG installation and service."""
    try:
        return searxng_runtime.status()
    except SearXNGError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/runtime/searxng/install")
def install_local_searxng(req: SearXNGInstallRequest):
    """Install pinned SearXNG source and dependencies after explicit approval."""
    if req.approved is not True:
        raise HTTPException(status_code=400, detail="Explicit user approval is required before installing SearXNG.")
    try:
        return searxng_runtime.start_install(approved=req.approved)
    except SearXNGError as exc:
        message = str(exc)
        status_code = 409 if "already in progress" in message else 400
        raise HTTPException(status_code=status_code, detail=message) from exc


@app.post("/api/runtime/searxng/start")
def start_local_searxng():
    try:
        if hasattr(searxng_runtime, "set_enabled"):
            return searxng_runtime.set_enabled(True)
        return searxng_runtime.start()
    except SearXNGError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/api/runtime/searxng/stop")
def stop_local_searxng():
    try:
        if hasattr(searxng_runtime, "set_enabled"):
            return searxng_runtime.set_enabled(False)
        return searxng_runtime.stop()
    except SearXNGError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/api/runtime/searxng/settings")
def update_searxng_settings(req: SearXNGSettingsRequest):
    """Enable or disable local SearXNG web search consistently."""
    try:
        if hasattr(searxng_runtime, "set_enabled"):
            return searxng_runtime.set_enabled(req.enabled)
        return searxng_runtime.start() if req.enabled else searxng_runtime.stop()
    except SearXNGError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/runtime/health")
def runtime_health():
    """Lightweight liveness check used by the Flutter process supervisor."""
    try:
        parent_supervision = int(os.getenv("AI_RESEARCH_DESKTOP_PARENT_PID", "0")) > 1
    except ValueError:
        parent_supervision = False
    return {
        "status": "ready",
        "service": "local-backend",
        "parent_process_supervision": parent_supervision,
    }


@app.get("/api/health")
def health():
    """Health check endpoint indicating LLM and tool status."""
    ollama_status = ollama.check_health()
    searx_status = searxng_runtime.status()
    searx_enabled = bool(searx_status.get("enabled", True))
    return {
        "status": "healthy",
        "stage": "Stage 2: Agent Logic & Backend",
        "owner": "Shivansh Goel",
        "ollama": ollama_status,
        "ai_ready": bool(ollama_status.get("online") and ollama_status.get("model_available")),
        "web_search_enabled": searx_enabled,
        "web_search_available": bool(searx_enabled and searx_status.get("api_online")),
        "web_search_provider": "local_searxng",
        "capabilities": [
            "General Web Search (local SearXNG; internet required for external engines)",
            "arXiv & Crossref Search",
            "Page-Aware PDF Text Extraction",
            "Autonomous Planning & Retry Loop",
            "Local PDF Analysis",
            "Hybrid Local and Academic Research",
            "Persistent Local Research History"
        ]
    }


def _searxng_web_search_enabled() -> bool:
    checker = getattr(searxng_runtime, "is_enabled", None)
    if callable(checker):
        return bool(checker())
    return bool(searxng_runtime.status().get("enabled", True))


def _validate_requested_model(model_name: Optional[str]) -> Optional[str]:
    cleaned = (model_name or "").strip()
    if not cleaned:
        return None
    status = ollama.check_health()
    if not status.get("online"):
        raise HTTPException(
            status_code=503,
            detail="Local Ollama service is offline. Start Ollama before selecting a specific model, or leave model selection on Automatic.",
        )
    installed = status.get("available_models") or []
    if not OllamaClient._matches_installed_model(cleaned, installed):
        raise HTTPException(
            status_code=400,
            detail=f"Model '{cleaned}' is not installed in Ollama. Select an installed model or download it first.",
        )
    return cleaned


def _validate_local_pdf_path(path: Optional[str]) -> Optional[str]:
    if not path:
        return None
    candidate = Path(path).expanduser().resolve()
    upload_root = Path(UPLOAD_DIR).resolve()
    example_root = (PROJECT_ROOT / "examples").resolve()
    if not (candidate.is_relative_to(upload_root) or candidate.is_relative_to(example_root)):
        raise HTTPException(status_code=400, detail="PDF path must refer to an uploaded file or a project example.")
    if not candidate.is_file() or candidate.suffix.lower() != ".pdf":
        raise HTTPException(status_code=400, detail="The selected PDF file does not exist or is invalid.")
    return str(candidate)


@app.post("/api/research/plan", response_model=List[SubTask])
def generate_plan(req: PlanRequest):
    """Generate subtasks and tool allocation matching the requested research depth."""
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty.")
    pdf_path = _validate_local_pdf_path(req.local_pdf_path)
    if req.mode in (ResearchMode.OFFLINE_MAC, ResearchMode.HYBRID) and not pdf_path:
        raise HTTPException(status_code=400, detail="Upload a PDF before planning offline or hybrid research.")
    tasks = agent.planner.create_plan(
        req.query,
        mode=req.mode,
        local_pdf_path=pdf_path,
        include_web=_searxng_web_search_enabled(),
    )
    return tasks[:req.max_subtasks]


@app.post("/api/research/run", response_model=ResearchReport)
def run_research(req: RunResearchRequest):
    """Execute end-to-end autonomous research workflow."""
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty.")
    pdf_path = _validate_local_pdf_path(req.local_pdf_path)
    if req.mode in (ResearchMode.OFFLINE_MAC, ResearchMode.HYBRID) and not pdf_path:
        raise HTTPException(status_code=400, detail="Upload a PDF before running offline or hybrid research.")
    selected_model = _validate_requested_model(req.model)
    with _research_run_lock:
        report = agent.run(
            query=req.query,
            mode=req.mode,
            local_pdf_path=pdf_path,
            max_subtasks=req.max_subtasks,
            auto_extract_top_pdf=req.auto_extract_top_pdf,
            include_web=_searxng_web_search_enabled(),
            model=selected_model,
        )
    history_store.save(report)
    return report


@app.get("/api/research/history")
def list_research_history(
    query: str = Query(default="", max_length=200),
    limit: int = Query(default=50, ge=1, le=100),
):
    """List locally saved report metadata, newest first."""
    return history_store.list_reports(query=query, limit=limit)


@app.get("/api/research/history/{report_id}", response_model=ResearchReport)
def get_research_history(report_id: str):
    """Retrieve a complete previously saved research report."""
    report = history_store.get(report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Research history item not found.")
    return report


@app.delete("/api/research/history/{report_id}")
def delete_research_history(report_id: str):
    """Delete one saved report from local research history."""
    if not history_store.delete(report_id):
        raise HTTPException(status_code=404, detail="Research history item not found.")
    return {"deleted": True, "id": report_id}


def _index_uploaded_pdf(file_path: str) -> dict:
    """Index an upload without racing an active research run's shared index."""
    with _research_run_lock:
        return agent.offline_analyzer.index_pdf(file_path)


@app.post("/api/research/upload-pdf")
async def upload_pdf(file: UploadFile = File(...)):
    """Safely store and index a bounded PDF upload."""
    original_name = (file.filename or "upload.pdf").replace("\\", "/").split("/")[-1]
    if not original_name or not original_name.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")

    max_bytes = int(os.getenv("MAX_PDF_UPLOAD_BYTES", str(50 * 1024 * 1024)))
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    restrict_private_permissions(Path(UPLOAD_DIR), is_dir=True)
    stored_name = f"{uuid.uuid4().hex}.pdf"
    file_path = os.path.abspath(os.path.join(UPLOAD_DIR, stored_name))
    total = 0
    header = bytearray()

    try:
        with open(file_path, "wb") as destination:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"PDF exceeds the {max_bytes}-byte upload limit.",
                    )
                if len(header) < 1024:
                    header.extend(chunk[: 1024 - len(header)])
                destination.write(chunk)
        restrict_private_permissions(Path(file_path), is_dir=False)

        if b"%PDF-" not in bytes(header):
            raise HTTPException(status_code=400, detail="Uploaded file does not contain a valid PDF header.")

        # PDF indexing mutates the same in-memory analyzer used by research runs.
        # Run it in a worker thread so waiting for the lock does not block the event loop.
        index_result = await asyncio.to_thread(_index_uploaded_pdf, file_path)
        if not index_result.get("success"):
            raise HTTPException(
                status_code=422,
                detail=index_result.get("error", "PDF could not be indexed."),
            )

        return {
            "message": f"Successfully uploaded and indexed '{original_name}'",
            "original_filename": original_name,
            "details": index_result,
            "file_path": file_path,
        }
    except HTTPException:
        Path(file_path).unlink(missing_ok=True)
        raise
    except OSError as exc:
        Path(file_path).unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail=f"Unable to store PDF: {exc}") from exc
    finally:
        await file.close()


@app.post("/api/research/export")
def export_research_report(req: ExportReportRequest):
    """
    Export research report into Markdown, HTML, or PDF format.
    Stage 4 UI & Report Generation (Pranav Singh).
    """
    fmt = req.format.lower()
    if fmt == "markdown" or fmt == "md":
        content = ReportGenerator.to_markdown(req.report)
        return Response(content=content, media_type="text/markdown", headers={
            "Content-Disposition": f'attachment; filename="report_{req.report.mode.value}.md"'
        })
    elif fmt == "html":
        content = ReportGenerator.to_html(req.report)
        return Response(content=content, media_type="text/html", headers={
            "Content-Disposition": f'attachment; filename="report_{req.report.mode.value}.html"'
        })
    elif fmt == "pdf":
        EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        pdf_path = os.path.join(EXPORT_DIR, f"report_{uuid.uuid4().hex}.pdf")
        ReportGenerator.to_pdf(req.report, pdf_path)
        return FileResponse(
            pdf_path,
            media_type="application/pdf",
            filename=f"report_{req.report.mode.value}.pdf"
        )
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported format '{fmt}'. Choose markdown, html, or pdf.")


@app.post("/api/research/verify", response_model=ResearchReport)
def verify_research_report(report: ResearchReport):
    """
    Explicit claim verification endpoint.
    Stage 3 Analysis & Verification (Deekshith R).
    """
    return agent.verifier.verify_report(report)
