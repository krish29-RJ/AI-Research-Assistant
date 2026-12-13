"""
FastAPI server for the AI Research Assistant local web helper.
Exposes local research, PDF, history, model and search-runtime endpoints.
"""

import asyncio
import hmac
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import json
import logging
import os
import re
import uuid
from pathlib import Path
from threading import Lock
from typing import Optional, List
from fastapi import FastAPI, Request, UploadFile, File, HTTPException, Query
from fastapi.responses import Response, FileResponse, HTMLResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from pypdf import PdfReader

from core.schemas import ResearchMode, ResearchReport, SubTask
from core.agent import AutonomousResearchAgent
from core.ollama_client import OllamaClient
from core.report_generator import ReportGenerator
from core.research_history import ResearchHistoryStore
from core.app_settings import ApplicationSettings, ApplicationSettingsStore
from core.runtime.paths import PROJECT_ROOT, get_data_dir
from research_tools.paths import restrict_private_permissions
from core.ollama_runtime.manager import OllamaRuntimeError, OllamaRuntimeManager
from core.ollama_runtime.model_manager import ModelDownloadError, OllamaModelManager
from core.searxng_runtime.manager import SearXNGError, SearXNGRuntimeManager
from research_tools.client import ResearchClient
from core.device_assessment.service import (
    apply_runtime_policy, collect_device_assessment,
)
from core.device_assessment.benchmark import (
    ModelNotInstalledError, benchmark_local_model,
)
from core.device_assessment.ollama_probe import OllamaProbeError

ollama_runtime = OllamaRuntimeManager()
ollama_model_manager = OllamaModelManager()
searxng_runtime = SearXNGRuntimeManager()
logger = logging.getLogger(__name__)


def _load_startup_settings(
    store: ApplicationSettingsStore, *, purpose: str
) -> ApplicationSettings:
    """Load local settings without enabling web search when preferences are corrupt."""
    try:
        return store.load()
    except ValueError as exc:
        logger.error("Local settings could not be loaded during %s: %s", purpose, exc)
        # Keep the original settings file untouched so the user can recover it.
        # General web search is opt-in when saved preferences cannot be trusted.
        return ApplicationSettings(searxng_enabled=False)


_effective_runtime_policy: dict | None = None
_runtime_policy_lock = Lock()


def _apply_startup_runtime_policy() -> dict:
    """Apply hardware-derived limits once before app-owned services start."""
    global _effective_runtime_policy
    with _runtime_policy_lock:
        if _effective_runtime_policy is None:
            try:
                applied = apply_runtime_policy(
                    ollama_clients=(ollama, agent.llm),
                    searxng_runtime=searxng_runtime,
                )
                _effective_runtime_policy = dict(applied["policy"])
                logger.info(
                    "Applied local hardware runtime policy: profile=%s policy=%s",
                    applied["compatibility"]["profile"],
                    _effective_runtime_policy,
                )
            except Exception:
                # Startup must remain available when a hardware probe fails.
                # Cache the same conservative limits that are actually applied.
                logger.exception(
                    "Could not detect hardware for adaptive runtime policy; using conservative limits."
                )
                ollama.num_ctx = 2048
                agent.llm.num_ctx = 2048
                configure_workers = getattr(searxng_runtime, "configure_worker_threads", None)
                if callable(configure_workers):
                    try:
                        configure_workers(1)
                    except Exception:
                        logger.exception("Could not apply the conservative SearXNG worker limit.")
                _effective_runtime_policy = {
                    "ollama_context_tokens": 2048,
                    "max_parallel_local_jobs": 1,
                    "suggested_searxng_threads": 1,
                    "max_parallel_page_fetches": 1,
                }
        return dict(_effective_runtime_policy)


@asynccontextmanager
async def app_lifespan(_app: FastAPI):
    """Release only child services owned by this backend process."""
    _apply_startup_runtime_policy()

    # Start only a previously installed per-user SearXNG component. Never
    # install it, bind a network interface, or contact a hosted instance here.
    try:
        startup_preferences = _load_startup_settings(
            settings_store, purpose="SearXNG startup"
        )
        agent.client.web_search_enabled = startup_preferences.searxng_enabled
        try:
            set_enabled = getattr(searxng_runtime, "set_enabled", None)
            if callable(set_enabled):
                set_enabled(startup_preferences.searxng_enabled)
            elif startup_preferences.searxng_enabled and searxng_runtime.status().get("installed"):
                searxng_runtime.start()
            elif not startup_preferences.searxng_enabled:
                stop_runtime = getattr(searxng_runtime, "stop", None)
                if callable(stop_runtime):
                    stop_runtime()
        except SearXNGError as exc:
            # Research API remains available for academic and offline work,
            # but keep a diagnostic so an auto-start/disable failure is visible.
            logger.warning("Could not apply saved SearXNG preference: %s", exc)
        yield
    finally:
        searxng_runtime.shutdown()
        ollama_model_manager.shutdown()
        ollama_runtime.shutdown()


app = FastAPI(
    title="AI Research Assistant - Backend API",
    version="1.0.0",
    description="Local research engine and helper API for the public web application",
    lifespan=app_lifespan,
)

# The public web client connects directly to the visitor's loopback helper.
_allowed_origins = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ALLOW_ORIGINS",
        "http://127.0.0.1:8000,http://localhost:8000,http://127.0.0.1:3000,http://localhost:3000,chrome-extension://pbleffkoncocbpcdnnhgpfpicecpdpad",
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Local-Auth", "X-AI-Research-Site-Origin"],
    # The HTTPS web edition calls its loopback-only helper. Modern Chromium
    # sends Access-Control-Request-Private-Network on that preflight; allow it
    # only for the explicit origins above (the launcher narrows this to one site).
    allow_private_network=True,
)

# Public web visitors connect to this loopback-only helper from the browser.
# The helper launcher supplies a fresh per-run token and an exact website origin.
# Direct local development can run without enabling this optional pairing guard.
LOCAL_API_AUTH_TOKEN = os.getenv("AI_RESEARCH_LOCAL_AUTH_TOKEN", "").strip()
EXTENSION_ID = os.getenv("AI_RESEARCH_EXTENSION_ID", "pbleffkoncocbpcdnnhgpfpicecpdpad").strip()
WEB_APP_ORIGIN = os.getenv("AI_RESEARCH_WEB_ORIGIN", "").strip()


@app.middleware("http")
async def protect_local_web_api(request, call_next):
    """Protect state-changing/local-data API routes when launched for the public web UI."""
    path = request.url.path
    if (
        not LOCAL_API_AUTH_TOKEN
        or not path.startswith("/api/")
        or path in {"/api/runtime/health", "/api/runtime/pair", "/api/runtime/extension-pair"}
        or request.method == "OPTIONS"
    ):
        return await call_next(request)

    origin = request.headers.get("origin", "")
    host = (request.url.hostname or "").lower()

    def denied(status_code: int, detail: str):
        response = JSONResponse({"detail": detail}, status_code=status_code)
        if origin in _allowed_origins:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Vary"] = "Origin"
        return response

    # Host validation prevents DNS-rebinding requests from reaching the local API.
    if host not in {"127.0.0.1", "localhost", "::1"}:
        return denied(403, "The local helper accepts loopback requests only.")
    if origin not in _allowed_origins:
        return denied(403, "This website origin is not approved for the local helper.")
    supplied_token = request.headers.get("x-local-auth", "")
    if not hmac.compare_digest(supplied_token, LOCAL_API_AUTH_TOKEN):
        return denied(401, "Local helper token is missing or invalid.")
    return await call_next(request)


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
UPLOAD_METADATA_DIR = DATA_DIR / "upload_metadata"
EXPORT_DIR = DATA_DIR / "exports"
settings_store = ApplicationSettingsStore(DATA_DIR / "app_settings.json")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
EXPORT_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_METADATA_DIR.mkdir(parents=True, exist_ok=True)
restrict_private_permissions(DATA_DIR, is_dir=True)
restrict_private_permissions(UPLOAD_DIR, is_dir=True)
restrict_private_permissions(UPLOAD_METADATA_DIR, is_dir=True)
restrict_private_permissions(EXPORT_DIR, is_dir=True)
_startup_settings = _load_startup_settings(
    settings_store, purpose="application initialization"
)
ollama.model = _startup_settings.preferred_model
agent.llm.model = _startup_settings.preferred_model
agent.client.web_search_enabled = _startup_settings.searxng_enabled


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
    hybrid_external_search_approved: bool = False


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
def application_entrypoint():
    """Identify the local helper API; the public browser interface is hosted separately."""
    return HTMLResponse(
        content=(
            "<!doctype html><html lang='en'><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<title>AI Research Assistant API</title>"
            "<body style='font:16px system-ui;max-width:680px;margin:12vh auto;padding:24px;color:#172033'>"
            "<h1>AI Research Assistant</h1>"
            "<p>The local research helper is running on this computer.</p>"
            "<p>Return to the AI Research Assistant website and connect it to this helper "
            "to use your local AI, PDFs, research history and SearXNG.</p>"
            "<p>For local development and QA, the original browser interface is available "
            "at <a href='/dev'>/dev</a>.</p>"
            "</body></html>"
        )
    )


@app.get("/dev", response_class=HTMLResponse)
def serve_ui():
    """Serve the optional legacy browser-based development and QA interface."""
    ui_path = PROJECT_ROOT / "ui" / "index.html"
    if ui_path.is_file():
        with ui_path.open("r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read())
    return HTMLResponse(content="<h3>Development UI not found.</h3>", status_code=404)


@app.get("/api/device-assessment")
def get_device_assessment():
    """Collect local hardware details and report the limits applied at startup."""
    result = collect_device_assessment()
    if _effective_runtime_policy is not None:
        result["compatibility"]["suggested_runtime_policy"] = dict(
            _effective_runtime_policy
        )
    return result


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
    """Persist the local web-search preference used by Settings and legacy UI clients."""
    try:
        current = settings_store.load()
        updated = current.model_copy(update={"searxng_enabled": req.enabled})
        return update_application_settings(updated)
    except ValueError as exc:
        raise HTTPException(status_code=500, detail="Local settings could not be loaded.") from exc


@app.get("/api/settings")
def get_application_settings():
    """Return validated preferences stored locally on this computer."""
    try:
        return settings_store.load().model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.put("/api/settings")
def update_application_settings(settings: ApplicationSettings):
    """Persist local preferences and apply the model choice to future runs."""
    try:
        saved = settings_store.save(settings)
    except OSError as exc:
        raise HTTPException(status_code=500, detail="Local settings could not be saved.") from exc

    with _research_run_lock:
        agent.client.web_search_enabled = saved.searxng_enabled
        try:
            set_enabled = getattr(searxng_runtime, "set_enabled", None)
            if callable(set_enabled):
                set_enabled(saved.searxng_enabled)
            elif saved.searxng_enabled:
                runtime_status = searxng_runtime.status()
                if runtime_status.get("installed") and not runtime_status.get("api_online"):
                    searxng_runtime.start()
            else:
                # The runtime manager stops only a process owned by this app.
                stop_runtime = getattr(searxng_runtime, "stop", None)
                if callable(stop_runtime):
                    stop_runtime()
        except SearXNGError as exc:
            # Keep the preference saved; academic research remains usable
            # when the optional local web-search service cannot be synchronized.
            logger.warning("Could not apply the saved SearXNG preference: %s", exc)

        ollama.model = saved.preferred_model
        agent.llm.model = saved.preferred_model
        ollama._is_online = None
        ollama._model_available = None
        agent.llm._is_online = None
        agent.llm._model_available = None
    return saved.model_dump()


@app.get("/api/runtime/health")
def runtime_health():
    """Lightweight liveness check used by the browser before pairing."""
    try:
        parent_supervision = int(os.getenv("AI_RESEARCH_DESKTOP_PARENT_PID", "0")) > 1
    except ValueError:
        parent_supervision = False
    result = {
        "status": "ready",
        "service": "local-backend",
        "parent_process_supervision": parent_supervision,
    }
    if LOCAL_API_AUTH_TOKEN:
        result["auth_required"] = True
    return result


@app.post("/api/runtime/pair")
def pair_local_connector(request: Request):
    """Pair the approved website directly with this local connector after a user click."""
    request_origin = request.headers.get("origin", "")
    host = (request.url.hostname or "").lower()

    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise HTTPException(status_code=403, detail="The local helper accepts loopback requests only.")
    if not LOCAL_API_AUTH_TOKEN:
        return {"auth_required": False}
    if not WEB_APP_ORIGIN or not hmac.compare_digest(request_origin, WEB_APP_ORIGIN):
        raise HTTPException(status_code=403, detail="This website origin is not approved by the local helper.")
    return {"token": LOCAL_API_AUTH_TOKEN, "expires_with_helper": True}


@app.post("/api/runtime/extension-pair")
def pair_chrome_extension(request: Request):
    """Issue the current helper token only to the trusted extension for the approved site."""
    expected_extension_origin = f"chrome-extension://{EXTENSION_ID}"
    request_origin = request.headers.get("origin", "")
    site_origin = request.headers.get("x-ai-research-site-origin", "")
    host = (request.url.hostname or "").lower()

    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise HTTPException(status_code=403, detail="The local helper accepts loopback requests only.")
    if not LOCAL_API_AUTH_TOKEN:
        raise HTTPException(status_code=503, detail="Automatic pairing is not enabled for this helper session.")
    if not hmac.compare_digest(request_origin, expected_extension_origin):
        raise HTTPException(status_code=403, detail="Only the official AI Research Assistant extension can pair.")
    if not WEB_APP_ORIGIN or not hmac.compare_digest(site_origin, WEB_APP_ORIGIN):
        raise HTTPException(status_code=403, detail="This website origin is not approved by the local helper.")

    return {"token": LOCAL_API_AUTH_TOKEN, "expires_with_helper": True}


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
    if req.mode == ResearchMode.HYBRID and req.hybrid_external_search_approved is not True:
        raise HTTPException(
            status_code=400,
            detail=(
                "Hybrid research requires explicit approval to send search terms "
                "from the question and, when needed, a short topic extracted "
                "from the PDF to arXiv and Crossref. Use Offline Mode "
                "to keep document-derived information on this device."
            ),
        )
    with _research_run_lock:
        report = agent.run(
            query=req.query,
            mode=req.mode,
            local_pdf_path=pdf_path,
            max_subtasks=req.max_subtasks,
            auto_extract_top_pdf=True,
            include_web=_searxng_web_search_enabled(),
            model=selected_model,
            hybrid_external_search_approved=req.hybrid_external_search_approved,
        )
    # Completed reports are always kept in local History. This is no longer
    # controlled by a user preference; the data remains on this computer.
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


def _uploaded_pdf_metadata(pdf_path: Path) -> dict:
    """Read optional upload metadata, validating fields and falling back safely."""
    metadata_path = UPLOAD_METADATA_DIR / f"{pdf_path.stem}.json"
    metadata = {}
    if metadata_path.is_file():
        try:
            loaded = json.loads(metadata_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                metadata = loaded
        except (OSError, json.JSONDecodeError):
            logger.warning("Ignoring unreadable metadata for uploaded PDF %s", pdf_path.name)

    # Reject booleans as counts even though bool is a subclass of int in Python.
    page_count = metadata.get("page_count")
    if not isinstance(page_count, int) or isinstance(page_count, bool) or page_count < 1:
        page_count = None

    display_name = metadata.get("original_filename")
    if not isinstance(display_name, str) or not display_name.strip():
        display_name = None

    if not display_name or page_count is None:
        try:
            reader = PdfReader(str(pdf_path), strict=False)
            if not display_name:
                title = getattr(reader.metadata, "title", None) if reader.metadata else None
                candidate_title = str(title).strip() if title else ""
                display_name = (
                    candidate_title
                    if candidate_title and candidate_title.casefold() not in {
                        "untitled", "untitled document", "reportlab"
                    }
                    else None
                )
            if page_count is None:
                extracted_page_count = len(reader.pages)
                page_count = extracted_page_count if extracted_page_count > 0 else None
        except Exception:
            # A damaged PDF should not make its library entry crash the listing.
            if page_count is None:
                page_count = None

    raw_name = str(display_name or "").replace("\\", "/").split("/")[-1]
    safe_name = "".join(character for character in raw_name if character.isprintable()).strip()
    if not safe_name:
        safe_name = f"Imported PDF ({pdf_path.stem[:8]})"

    stat = pdf_path.stat()
    chunks_indexed = metadata.get("chunks_indexed")
    if (
        not isinstance(chunks_indexed, int)
        or isinstance(chunks_indexed, bool)
        or chunks_indexed < 0
    ):
        chunks_indexed = None

    # Normalize all timestamps to fixed-width UTC ISO strings. This makes
    # descending string sorting chronological even when metadata had offsets.
    uploaded_at = metadata.get("uploaded_at")
    parsed_uploaded_at = None
    if isinstance(uploaded_at, str) and uploaded_at.strip():
        try:
            parsed_uploaded_at = datetime.fromisoformat(
                uploaded_at.strip().replace("Z", "+00:00")
            )
            if parsed_uploaded_at.tzinfo is None:
                parsed_uploaded_at = parsed_uploaded_at.replace(tzinfo=timezone.utc)
            parsed_uploaded_at = parsed_uploaded_at.astimezone(timezone.utc)
        except (ValueError, OverflowError):
            parsed_uploaded_at = None
    if parsed_uploaded_at is None:
        parsed_uploaded_at = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)
    normalized_uploaded_at = parsed_uploaded_at.isoformat(timespec="microseconds")

    return {
        "id": pdf_path.stem,
        "filename": safe_name,
        "size_bytes": stat.st_size,
        "page_count": page_count,
        "chunks_indexed": chunks_indexed,
        "uploaded_at": normalized_uploaded_at,
        "file_path": str(pdf_path.resolve()),
        "download_url": f"/api/library/pdfs/{pdf_path.stem}/content",
    }


@app.get("/api/library/pdfs")
def list_uploaded_pdfs(
    query: str = Query(default="", max_length=200),
    limit: int = Query(default=100, ge=1, le=500),
):
    """List PDFs uploaded into the app's managed local upload folder."""
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    search = query.strip().casefold()
    items = []
    for pdf_path in UPLOAD_DIR.glob("*.pdf"):
        if pdf_path.is_symlink() or not pdf_path.is_file():
            continue
        try:
            item = _uploaded_pdf_metadata(pdf_path)
        except OSError:
            continue
        if search and search not in item["filename"].casefold():
            continue
        items.append(item)
    items.sort(key=lambda item: item["uploaded_at"], reverse=True)
    return {"items": items[:limit], "total": len(items)}


@app.get("/api/library/pdfs/{file_id}/content")
def open_uploaded_pdf(file_id: str):
    """Open one PDF by its generated upload ID; never accepts a filesystem path."""
    if not re.fullmatch(r"[0-9a-f]{32}", file_id):
        raise HTTPException(status_code=404, detail="PDF not found.")
    candidate = UPLOAD_DIR / f"{file_id}.pdf"
    try:
        resolved = candidate.resolve(strict=True)
        if resolved.parent != UPLOAD_DIR.resolve() or not resolved.is_file():
            raise FileNotFoundError
        metadata = _uploaded_pdf_metadata(resolved)
    except (OSError, FileNotFoundError):
        raise HTTPException(status_code=404, detail="PDF not found.")
    return FileResponse(
        resolved,
        media_type="application/pdf",
        filename=metadata["filename"],
        content_disposition_type="inline",
    )


@app.delete("/api/library/pdfs/{file_id}")
def delete_uploaded_pdf(file_id: str):
    """Delete one managed PDF upload and evict its cached passages."""
    if not re.fullmatch(r"[0-9a-f]{32}", file_id):
        raise HTTPException(status_code=404, detail="PDF not found.")

    candidate = UPLOAD_DIR / f"{file_id}.pdf"
    metadata_path = UPLOAD_METADATA_DIR / f"{file_id}.json"
    temporary_metadata_path = metadata_path.with_name(metadata_path.name + ".tmp")

    # Deletion shares the research/index lock so an active run cannot keep
    # retrieving passages from a document while it is being removed.
    with _research_run_lock:
        if candidate.is_symlink():
            raise HTTPException(status_code=404, detail="PDF not found.")
        try:
            resolved = candidate.resolve(strict=True)
            if resolved.parent != UPLOAD_DIR.resolve() or not resolved.is_file():
                raise FileNotFoundError
        except OSError:
            raise HTTPException(status_code=404, detail="PDF not found.")

        try:
            resolved.unlink()
        except OSError as exc:
            raise HTTPException(
                status_code=500,
                detail="The PDF could not be deleted from local storage.",
            ) from exc

        metadata_deleted = True
        for sidecar_path in (metadata_path, temporary_metadata_path):
            try:
                sidecar_path.unlink(missing_ok=True)
            except OSError:
                metadata_deleted = False
                logger.warning(
                    "PDF %s was deleted, but metadata file %s could not be removed.",
                    file_id,
                    sidecar_path,
                    exc_info=True,
                )

        try:
            indexed_documents_removed = agent.offline_analyzer.remove_pdf(str(resolved))
        except Exception:
            # The file is already gone. Clearing this transient cache is safer
            # than leaving any possibly stale passages available to research.
            logger.exception("Could not evict cached passages for deleted PDF %s.", file_id)
            agent.offline_analyzer.clear()
            indexed_documents_removed = 0

    return {
        "deleted": True,
        "id": file_id,
        "indexed_documents_removed": indexed_documents_removed,
        "metadata_deleted": metadata_deleted,
    }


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
    upload_completed = False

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

        UPLOAD_METADATA_DIR.mkdir(parents=True, exist_ok=True)
        metadata_path = UPLOAD_METADATA_DIR / f"{Path(stored_name).stem}.json"
        metadata = {
            "original_filename": original_name,
            "page_count": index_result.get("page_count"),
            "chunks_indexed": index_result.get("chunks_indexed"),
            "sha256": index_result.get("sha256"),
            "uploaded_at": datetime.now(timezone.utc).isoformat(),
        }
        temporary_metadata = metadata_path.with_name(metadata_path.name + ".tmp")
        with temporary_metadata.open("w", encoding="utf-8") as output:
            json.dump(metadata, output, ensure_ascii=False, indent=2)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
        try:
            temporary_metadata.chmod(0o600)
        except OSError:
            pass
        os.replace(temporary_metadata, metadata_path)

        upload_completed = True
        return {
            "message": f"Successfully uploaded and indexed '{original_name}'",
            "original_filename": original_name,
            "details": index_result,
            "file_path": file_path,
        }
    except HTTPException:
        Path(file_path).unlink(missing_ok=True)
        (UPLOAD_METADATA_DIR / f"{Path(stored_name).stem}.json").unlink(missing_ok=True)
        raise
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Unable to store PDF metadata: {exc}") from exc
    except Exception as exc:
        logger.exception("Unexpected failure while processing uploaded PDF %s.", stored_name)
        raise HTTPException(
            status_code=500,
            detail="The uploaded PDF could not be processed. No upload was retained.",
        ) from exc
    finally:
        if not upload_completed:
            # Also covers task cancellation and unexpected indexing failures.
            # Never leave a partial upload or metadata sidecar behind.
            for failed_path in (
                Path(file_path),
                UPLOAD_METADATA_DIR / f"{Path(stored_name).stem}.json",
                UPLOAD_METADATA_DIR / f"{Path(stored_name).stem}.json.tmp",
            ):
                try:
                    failed_path.unlink(missing_ok=True)
                except OSError:
                    logger.warning("Could not remove failed upload artifact %s.", failed_path, exc_info=True)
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
