"""
FastAPI Server for AI Research Assistant Backend.
Exposes endpoints for Pranav's Flutter UI and Deekshith's verification pipeline.
"""

import os
import shutil
import time
from typing import Optional, List
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Query
from fastapi.responses import Response, FileResponse, HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from core.schemas import ResearchMode, ResearchReport, SubTask
from core.agent import AutonomousResearchAgent
from core.ollama_client import OllamaClient
from core.offline_analyzer import OfflinePDFAnalyzer
from core.android_bridge import AndroidOnDeviceBridge, AndroidInferenceRequest
from core.report_generator import ReportGenerator
from core.verification import ClaimVerifier

app = FastAPI(
    title="AI Research Assistant - Backend API",
    version="1.0.0",
    description="Agent Logic & Backend Stage (Shivansh Goel)"
)

# Enable CORS for Flutter Desktop and Web clients
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

agent = AutonomousResearchAgent()
ollama = OllamaClient()
android_bridge = AndroidOnDeviceBridge()
UPLOAD_DIR = "data/uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)


class PlanRequest(BaseModel):
    query: str
    mode: ResearchMode = ResearchMode.ONLINE
    local_pdf_path: Optional[str] = None


class RunResearchRequest(BaseModel):
    query: str
    mode: ResearchMode = ResearchMode.ONLINE
    local_pdf_path: Optional[str] = None
    max_subtasks: int = 3
    auto_extract_top_pdf: bool = True


class ExportReportRequest(BaseModel):
    report: ResearchReport
    format: str = "markdown"  # "markdown", "html", "pdf"


@app.get("/", response_class=HTMLResponse)
def serve_ui():
    """Serve the desktop research assistant user interface."""
    ui_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "ui", "index.html")
    if os.path.exists(ui_path):
        with open(ui_path, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read())
    return HTMLResponse(content="<h3>Desktop UI not found.</h3>", status_code=404)


@app.get("/api/health")
def health():
    """Health check endpoint indicating LLM and tool status."""
    ollama_status = ollama.check_health()
    return {
        "status": "healthy",
        "stage": "Stage 2: Agent Logic & Backend",
        "owner": "Shivansh Goel",
        "ollama": ollama_status,
        "android_bridge": android_bridge.get_hardware_status(),
        "capabilities": [
            "arXiv & Crossref Search",
            "Page-Aware PDF Text Extraction",
            "Autonomous Planning & Retry Loop",
            "Mac Offline PDF Analysis",
            "Android On-Device AI Prototype"
        ]
    }


@app.post("/api/research/plan", response_model=List[SubTask])
def generate_plan(req: PlanRequest):
    """Generate subtasks and tool allocation before execution."""
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty.")
    return agent.planner.create_plan(req.query, mode=req.mode, local_pdf_path=req.local_pdf_path)


@app.post("/api/research/run", response_model=ResearchReport)
def run_research(req: RunResearchRequest):
    """Execute end-to-end autonomous research workflow."""
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty.")
    return agent.run(
        query=req.query,
        mode=req.mode,
        local_pdf_path=req.local_pdf_path,
        max_subtasks=req.max_subtasks,
        auto_extract_top_pdf=req.auto_extract_top_pdf
    )


@app.post("/api/research/upload-pdf")
async def upload_pdf(file: UploadFile = File(...)):
    """Upload and index a local PDF file for Mac offline analysis."""
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")

    file_path = os.path.join(UPLOAD_DIR, file.filename)
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    index_result = agent.offline_analyzer.index_pdf(file_path)
    return {
        "message": f"Successfully uploaded and indexed '{file.filename}'",
        "details": index_result,
        "file_path": file_path
    }


@app.get("/api/android/device")
def get_android_specs():
    """Get Android on-device hardware specs and Flutter method channel contract."""
    req = AndroidInferenceRequest(query="Sample on-device prompt")
    return {
        "hardware": android_bridge.get_hardware_status(),
        "flutter_method_channel_example": android_bridge.format_flutter_payload(req)
    }


@app.post("/api/android/inference")
def run_android_inference(req: AndroidInferenceRequest):
    """Simulate on-device inference pass."""
    return android_bridge.dispatch_inference(req)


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
        export_dir = "data/exports"
        os.makedirs(export_dir, exist_ok=True)
        pdf_path = os.path.join(export_dir, f"report_{int(time.time())}.pdf")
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
