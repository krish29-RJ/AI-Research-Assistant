"""Private, single-owner FastAPI entry point for the Vercel web deployment.

The existing api.server module is imported only to reuse its research engine and
Pydantic request/export models. Its local FastAPI routes are never mounted here.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import math
import os
import re
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

# The original backend creates its local SQLite/settings folders on import.
# Keep those compatibility objects ephemeral in the serverless runtime.
os.environ.setdefault("AI_RESEARCH_ASSISTANT_DATA_DIR", "/tmp/ai-research-assistant")
os.environ.setdefault("OLLAMA_TIMEOUT_SEC", "3")

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field, ValidationError
from pypdf import PdfReader
from starlette.concurrency import run_in_threadpool

from api import server as backend
from api.web_security import (
    MAX_SESSION_TTL_SECONDS,
    MIN_SESSION_TTL_SECONDS,
    create_csrf_token,
    create_session_token,
    verify_password,
    verify_session_token,
)
from api.web_storage import (
    DOCUMENT_ID_PATTERN,
    MAX_DOCUMENT_BYTES,
    WebStorage,
    WebStorageError,
)

logger = logging.getLogger(__name__)

SESSION_COOKIE = "ara_session"
CSRF_COOKIE = "ara_csrf"
RESEARCH_QUEUE_TOPIC = "research-runs"
UPLOAD_PART_SIZE = 3 * 1024 * 1024
UPLOAD_SESSION_TTL_SECONDS = 2 * 60 * 60
MAX_LOGIN_ATTEMPTS = 8
LOGIN_WINDOW_SECONDS = 15 * 60

# Hosted mode must never contact the device-local Ollama or SearXNG services.
backend.agent.client.web_search_enabled = False
backend.agent.llm._is_online = False
backend.agent.llm._model_available = False
backend.agent.llm._embedding_model_available = False
backend.agent.llm.timeout_sec = 3
backend.agent.offline_analyzer.embedding_client = None
backend.ollama._is_online = False
backend.ollama._model_available = False

app = FastAPI(
    title="AI Research Assistant — Private Web",
    version="1.0.0",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=1024)


class UploadStartRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    size_bytes: int = Field(gt=0, le=MAX_DOCUMENT_BYTES)


class ResearchPlanRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    mode: backend.ResearchMode = backend.ResearchMode.ONLINE
    local_pdf_path: str | None = None
    max_subtasks: int = Field(default=3, ge=1, le=5)


class WebResearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    mode: backend.ResearchMode = backend.ResearchMode.ONLINE
    local_pdf_path: str | None = None
    max_subtasks: int = Field(default=3, ge=1, le=5)
    hybrid_external_search_approved: bool = False


class ExportReportRequest(BaseModel):
    report: backend.ResearchReport
    format: str = Field(default="markdown", max_length=20)


def _auth_config() -> tuple[str, str, str, int] | None:
    username = os.getenv("WEB_USERNAME", "").strip()
    password_hash = os.getenv("WEB_PASSWORD_HASH", "").strip()
    secret = os.getenv("WEB_SESSION_SECRET", "")
    if not username or not password_hash or len(secret.encode("utf-8")) &lt; 32:
        return None
    if not re.fullmatch(
        r"pbkdf2_sha256\$[0-9]{6,7}\$[A-Za-z0-9_-]+\$[A-Za-z0-9_-]+",
        password_hash,
    ):
        return None
    try:
        ttl = int(os.getenv("WEB_SESSION_TTL_SECONDS", "43200"))
    except ValueError:
        return None
    if not MIN_SESSION_TTL_SECONDS &lt;= ttl &lt;= MAX_SESSION_TTL_SECONDS:
        return None
    return username, password_hash, secret, ttl


def get_storage() -&gt; WebStorage:
    """Create a lightweight adapter; credentials are read from runtime env vars."""
    return WebStorage()


def _storage_or_503() -&gt; WebStorage:
    try:
        return get_storage()
    except WebStorageError as exc:
        raise HTTPException(
            status_code=503,
            detail="Private cloud storage is not configured or is temporarily unavailable.",
        ) from exc


def _session_user(request: Request) -&gt; str | None:
    config = _auth_config()
    if config is None:
        return None
    return verify_session_token(request.cookies.get(SESSION_COOKIE), config[2])


def _secure_response(response: Response, request: Request | None = None) -&gt; Response:
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Cache-Control"] = "no-store"
    if request is not None and request.url.scheme == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


@app.middleware("http")
async def enforce_private_session(request: Request, call_next):
    path = request.url.path
    public_paths = {
        "/",
        "/web-auth.js",
        "/api/auth/login",
        "/api/auth/session",
        "/api/health",
        "/api/runtime/health",
    }
    if path not in public_paths:
        username = _session_user(request)
        if not username:
            return _secure_response(
                JSONResponse({"detail": "Authentication required."}, status_code=401),
                request,
            )
        request.state.web_user = username
        if request.method.upper() not in {"GET", "HEAD", "OPTIONS"}:
            cookie_value = request.cookies.get(CSRF_COOKIE, "")
            header_value = request.headers.get("x-csrf-token", "")
            origin = request.headers.get("origin")
            configured_origin = os.getenv("WEB_PUBLIC_ORIGIN", "").rstrip("/")
            if origin and configured_origin and origin.rstrip("/") != configured_origin:
                return _secure_response(
                    JSONResponse({"detail": "Request origin is not allowed."}, status_code=403),
                    request,
                )
            if (
                not cookie_value
                or not header_value
                or not hmac.compare_digest(cookie_value, header_value)
            ):
                return _secure_response(
                    JSONResponse(
                        {"detail": "Request security check failed. Refresh and try again."},
                        status_code=403,
                    ),
                    request,
                )

    try:
        response = await call_next(request)
    except Exception:
        logger.exception("Unhandled private web request error: %s %s", request.method, path)
        response = JSONResponse(
            {"detail": "The request could not be completed. Please try again."},
            status_code=500,
        )
    return _secure_response(response, request)


def _web_html() -&gt; str:
    ui_path = backend.PROJECT_ROOT / "ui" / "index.html"
    source = ui_path.read_text(encoding="utf-8")
    source = source.replace(
        "&lt;script&gt;\n  let currentMode",
        "&lt;script&gt;\n  window.__ARA_WEB_MODE__ = true;\n  let currentMode",
        1,
    )

    old_init = """  async function initializeApplication() {
    await refreshSettingsPage();
    await checkHealth();"""
    new_init = """  async function checkWebHealth() {
    const badge = document.getElementById("systemStatus");
    try {
      const response = await fetch("/api/health");
      const data = await response.json();
      if (!response.ok || data.status !== "healthy") {
        throw new Error(data.detail || "Hosted research service is unavailable.");
      }
      badge.textContent = "Private cloud workspace · Academic providers available";
      badge.className = "status-badge status-online";
    } catch (error) {
      badge.textContent = "Hosted service unavailable";
      badge.className = "status-badge status-warning";
    }
  }

  async function initializeApplication() {
    if (window.__ARA_WEB_MODE__) {
      await checkWebHealth();
      const requestedPage = window.location.hash.slice(1);
      const allowedPages = ["research", "library", "history", "about"];
      const initialPage = allowedPages.includes(requestedPage) ? requestedPage : "research";
      navigateToPage(initialPage, { updateHash: !allowedPages.includes(requestedPage) });
      return;
    }
    await refreshSettingsPage();
    await checkHealth();"""
    if old_init not in source:
        raise HTTPException(status_code=500, detail="The browser workspace could not be prepared.")
    source = source.replace(old_init, new_init, 1)
    source = source.replace(
        "&lt;title&gt;AI Research Assistant - Desktop Interface&lt;/title&gt;",
        "&lt;title&gt;AI Research Assistant · Private Web&lt;/title&gt;",
        1,
    )
    source = source.replace(
        "&lt;/head&gt;",
        """&lt;style&gt;
          #page-settings,[data-page-link="settings"] { display:none !important; }
          .private-web-login-logout { margin-left:10px; }
        &lt;/style&gt;
        &lt;/head&gt;""",
        1,
    )
    source = source.replace(
        "&lt;/body&gt;",
        '&lt;script src="/web-auth.js" defer&gt;&lt;/script&gt;\n&lt;/body&gt;',
        1,
    )
    return source


@app.get("/", response_class=HTMLResponse)
def web_workspace():
    return HTMLResponse(_web_html())


@app.get("/web-auth.js")
def web_auth_script():
    js_path = backend.PROJECT_ROOT / "ui" / "web-auth.js"
    if not js_path.is_file():
        raise HTTPException(status_code=404, detail="Web authentication script not found.")
    return Response(
        js_path.read_text(encoding="utf-8"),
        media_type="application/javascript",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/auth/session")
def get_session(request: Request):
    username = _session_user(request)
    return {"enabled": True, "authenticated": bool(username), "username": username}


def _login_rate_key(storage: WebStorage, client_key: str, secret: str) -&gt; str:
    digest = hmac.new(secret.encode("utf-8"), client_key.encode("utf-8"), hashlib.sha256)
    return f"rate-limits/login/{digest.hexdigest()}.json"


def _check_and_record_login_attempt(
    storage: WebStorage, client_key: str, secret: str
) -&gt; bool:
    now = int(time.time())
    pathname = _login_rate_key(storage, client_key, secret)
    record = storage.get_json(pathname) or {"attempts": []}
    attempts = [
        int(value) for value in record.get("attempts", [])
        if isinstance(value, int) and now - value &lt; LOGIN_WINDOW_SECONDS
    ]
    if len(attempts) &gt;= MAX_LOGIN_ATTEMPTS:
        return False
    attempts.append(now)
    storage.put_json(pathname, {"attempts": attempts})
    return True


def _clear_login_attempts(storage: WebStorage, client_key: str, secret: str) -&gt; None:
    storage.delete(_login_rate_key(storage, client_key, secret))


@app.post("/api/auth/login")
def login(request_data: LoginRequest, request: Request):
    config = _auth_config()
    if config is None:
        raise HTTPException(
            status_code=503,
            detail="Private login is not configured. Add the required WEB_* environment variables.",
        )
    username, password_hash, secret, ttl = config
    origin = request.headers.get("origin")
    public_origin = os.getenv("WEB_PUBLIC_ORIGIN", "").rstrip("/")
    if origin and public_origin and origin.rstrip("/") != public_origin:
        raise HTTPException(status_code=403, detail="Login origin is not allowed.")

    storage = _storage_or_503()
    client_key = request.client.host if request.client else "unknown"
    if not _check_and_record_login_attempt(storage, client_key, secret):
        raise HTTPException(
            status_code=429,
            detail="Too many login attempts. Try again in 15 minutes.",
        )

    username_ok = hmac.compare_digest(request_data.username.strip(), username)
    password_ok = verify_password(request_data.password, password_hash)
    if not (username_ok and password_ok):
        raise HTTPException(status_code=401, detail="Invalid username or password.")

    _clear_login_attempts(storage, client_key, secret)
    session_token = create_session_token(username, secret, ttl_seconds=ttl)
    csrf_token = create_csrf_token()
    response = JSONResponse({"authenticated": True, "username": username})
    response.set_cookie(
        SESSION_COOKIE,
        session_token,
        max_age=ttl,
        httponly=True,
        secure=os.getenv("WEB_COOKIE_SECURE", "true").strip().lower()
        not in {"0", "false", "no"},
        samesite="strict",
        path="/",
    )
    response.set_cookie(
        CSRF_COOKIE,
        csrf_token,
        max_age=ttl,
        httponly=False,
        secure=os.getenv("WEB_COOKIE_SECURE", "true").strip().lower()
        not in {"0", "false", "no"},
        samesite="strict",
        path="/",
    )
    return response


@app.post("/api/auth/logout")
def logout():
    response = JSONResponse({"authenticated": False})
    secure_cookie = os.getenv("WEB_COOKIE_SECURE", "true").strip().lower() not in {
        "0", "false", "no"
    }
    response.delete_cookie(
        SESSION_COOKIE, path="/", secure=secure_cookie, httponly=True, samesite="strict"
    )
    response.delete_cookie(
        CSRF_COOKIE, path="/", secure=secure_cookie, httponly=False, samesite="strict"
    )
    return response


@app.get("/api/health")
def public_health():
    configured = bool(
        _auth_config()
        and (os.getenv("BLOB_READ_WRITE_TOKEN") or os.getenv("BLOB_STORE_ID"))
    )
    return {
        "status": "healthy" if configured else "degraded",
        "application": "AI Research Assistant",
        "mode": "private_web",
        "research_providers": ["arXiv", "Crossref"],
        "local_ollama": "not_available_in_hosted_mode",
        "local_searxng": "not_available_in_hosted_mode",
        "storage_configured": bool(
            os.getenv("BLOB_READ_WRITE_TOKEN") or os.getenv("BLOB_STORE_ID")
        ),
    }


@app.get("/api/runtime/health")
def runtime_health():
    return {"status": "ready", "service": "private-web-backend"}


def _pdf_id_from_ui(value: str | None) -&gt; str | None:
    if not value:
        return None
    if not value.startswith("blob:"):
        raise HTTPException(
            status_code=400,
            detail="The selected document is not in the private cloud PDF library.",
        )
    document_id = value[5:]
    if not DOCUMENT_ID_PATTERN.fullmatch(document_id):
        raise HTTPException(status_code=400, detail="The selected PDF is invalid.")
    return document_id


def _temporary_pdf(storage: WebStorage, document_id: str):
    temp = tempfile.NamedTemporaryFile(prefix="ara-web-", suffix=".pdf", delete=False)
    temp.close()
    try:
        path = storage.get_document_to_file(document_id, temp.name)
    except WebStorageError as exc:
        Path(temp.name).unlink(missing_ok=True)
        raise HTTPException(status_code=404, detail="The selected PDF was not found.") from exc
    return path


@app.post("/api/research/plan")
def preview_research_plan(request_data: ResearchPlanRequest):
    query = request_data.query.strip()
    if not query:
        raise HTTPException(status_code=422, detail="Enter a research topic.")
    pdf_id = _pdf_id_from_ui(request_data.local_pdf_path)
    if request_data.mode in (backend.ResearchMode.OFFLINE_MAC, backend.ResearchMode.HYBRID):
        if not pdf_id:
            raise HTTPException(status_code=400, detail="Upload a PDF before using this research mode.")
    if pdf_id and not _storage_or_503().get_document_metadata(pdf_id):
        raise HTTPException(status_code=404, detail="The selected PDF was not found.")

    local_path = None
    try:
        if pdf_id:
            local_path = _temporary_pdf(_storage_or_503(), pdf_id)
        tasks = backend.agent.planner.create_plan(
            query,
            mode=request_data.mode,
            local_pdf_path=str(local_path) if local_path else None,
            include_web=False,
        )
        return tasks[: request_data.max_subtasks]
    finally:
        if local_path:
            local_path.unlink(missing_ok=True)


@app.post("/api/research/run")
async def start_research_job(request_data: WebResearchRequest):
    query = request_data.query.strip()
    if not query:
        raise HTTPException(status_code=422, detail="Enter a research topic.")
    pdf_id = _pdf_id_from_ui(request_data.local_pdf_path)
    if request_data.mode in (backend.ResearchMode.OFFLINE_MAC, backend.ResearchMode.HYBRID):
        if not pdf_id:
            raise HTTPException(status_code=400, detail="Upload a PDF before using this research mode.")
    if request_data.mode == backend.ResearchMode.HYBRID and not request_data.hybrid_external_search_approved:
        raise HTTPException(
            status_code=400,
            detail="Hybrid research requires your approval to send research terms to arXiv and Crossref.",
        )

    storage = _storage_or_503()
    if pdf_id and not storage.get_document_metadata(pdf_id):
        raise HTTPException(status_code=404, detail="The selected PDF was not found.")

    job_id = uuid4().hex
    job = {
        "job_id": job_id,
        "status": "queued",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "attempts": 0,
        "request": {
            "query": query,
            "mode": request_data.mode.value,
            "pdf_id": pdf_id,
            "max_subtasks": request_data.max_subtasks,
            "hybrid_external_search_approved": request_data.hybrid_external_search_approved,
        },
    }
    storage.save_job(job_id, job)
    try:
        from datetime import timedelta
        from vercel.queue import send

        message_id = await send(
            RESEARCH_QUEUE_TOPIC,
            {"job_id": job_id},
            idempotency_key=job_id,
            retention=timedelta(hours=24),
        )
        if message_id is None:
            logger.info("Research job %s was accepted for deferred delivery.", job_id)
    except Exception as exc:
        job.update({
            "status": "failed",
            "error": "The research queue is unavailable. Please try again later.",
            "completed_at": datetime.now(timezone.utc).isoformat(),
        })
        storage.save_job(job_id, job)
        logger.exception("Could not enqueue research job %s.", job_id)
        raise HTTPException(
            status_code=503,
            detail="The durable research queue is not configured or is temporarily unavailable.",
        ) from exc
    return JSONResponse(
        status_code=202,
        content={"job_id": job_id, "status": "queued"},
    )


@app.get("/api/research/jobs/{job_id}")
def get_research_job(job_id: str):
    storage = _storage_or_503()
    job = storage.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Research job not found.")
    if job.get("status") == "completed" and job.get("report_id"):
        report = storage.get_report(job["report_id"])
        if report is None:
            raise HTTPException(status_code=500, detail="The completed research report is missing.")
        return {**job, "report": report.model_dump(mode="json")}
    return job


@app.get("/api/research/history")
def list_research_history(query: str = "", limit: int = 50):
    if len(query) &gt; 200:
        raise HTTPException(status_code=422, detail="Search text is too long.")
    return _storage_or_503().list_reports(query=query.strip(), limit=limit)


@app.get("/api/research/history/{report_id}")
def get_research_history(report_id: str):
    report = _storage_or_503().get_report(report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Research history item not found.")
    return report.model_dump(mode="json")


@app.delete("/api/research/history/{report_id}")
def delete_research_history(report_id: str):
    deleted = _storage_or_503().delete_report(report_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Research history item not found.")
    return {"deleted": True, "id": report_id}


@app.post("/api/library/uploads")
def start_pdf_upload(request_data: UploadStartRequest, request: Request):
    filename = request_data.filename.replace("\\", "/").split("/")[-1].strip()
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")
    if request_data.size_bytes &gt; MAX_DOCUMENT_BYTES:
        raise HTTPException(status_code=413, detail="PDF files cannot exceed 50 MB.")
    upload_id = uuid4().hex
    part_count = math.ceil(request_data.size_bytes / UPLOAD_PART_SIZE)
    session = {
        "upload_id": upload_id,
        "owner": request.state.web_user,
        "filename": filename[:255],
        "size_bytes": request_data.size_bytes,
        "part_count": part_count,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "expires_at": int(time.time()) + UPLOAD_SESSION_TTL_SECONDS,
    }
    _storage_or_503().save_upload_session(upload_id, session)
    return {
        "upload_id": upload_id,
        "part_size": UPLOAD_PART_SIZE,
        "part_count": part_count,
    }


@app.put("/api/library/uploads/{upload_id}/parts/{part_index}")
async def upload_pdf_part(upload_id: str, part_index: int, file: UploadFile = File(...)):
    storage = _storage_or_503()
    session = storage.get_upload_session(upload_id)
    if not session or int(session.get("expires_at", 0)) &lt;= int(time.time()):
        raise HTTPException(status_code=404, detail="PDF upload session expired.")
    if session.get("owner") != getattr(file, "web_user", session.get("owner")):
        raise HTTPException(status_code=403, detail="PDF upload session does not belong to this owner.")
    part_count = int(session.get("part_count", 0))
    total_size = int(session.get("size_bytes", 0))
    if part_index &lt; 0 or part_index &gt;= part_count:
        raise HTTPException(status_code=404, detail="PDF upload part not found.")
    expected_size = min(UPLOAD_PART_SIZE, total_size - part_index * UPLOAD_PART_SIZE)
    content = await file.read(UPLOAD_PART_SIZE + 1)
    await file.close()
    if len(content) != expected_size:
        raise HTTPException(status_code=400, detail="PDF upload part has an unexpected size.")
    await run_in_threadpool(storage.put_upload_part, upload_id, part_index, content)
    return {"stored": True, "part_index": part_index}


@app.post("/api/library/uploads/{upload_id}/complete")
def complete_pdf_upload(upload_id: str, request: Request):
    storage = _storage_or_503()
    session = storage.get_upload_session(upload_id)
    if not session or int(session.get("expires_at", 0)) &lt;= int(time.time()):
        raise HTTPException(status_code=404, detail="PDF upload session expired.")
    if session.get("owner") != request.state.web_user:
        raise HTTPException(status_code=403, detail="PDF upload session does not belong to this owner.")

    total_size = int(session.get("size_bytes", 0))
    part_count = int(session.get("part_count", 0))
    document_id = uuid4().hex
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(prefix="ara-upload-", suffix=".pdf", delete=False) as output:
            temp_path = Path(output.name)
            actual_size = 0
            first_bytes = bytearray()
            for index in range(part_count):
                part = storage.get_upload_part(upload_id, index)
                if part is None:
                    raise HTTPException(status_code=400, detail="One or more PDF upload parts are missing.")
                actual_size += len(part)
                if len(first_bytes) &lt; 1024:
                    first_bytes.extend(part[: 1024 - len(first_bytes)])
                output.write(part)
            output.flush()
            os.fsync(output.fileno())

        if actual_size != total_size or b"%PDF-" not in bytes(first_bytes):
            raise HTTPException(status_code=400, detail="The uploaded file is not a complete, valid PDF.")
        try:
            reader = PdfReader(str(temp_path), strict=False)
            page_count = len(reader.pages)
        except Exception as exc:
            raise HTTPException(status_code=422, detail="The PDF could not be opened or parsed.") from exc
        if page_count &lt; 1:
            raise HTTPException(status_code=422, detail="The uploaded PDF contains no readable pages.")

        storage.put_document_file(document_id, temp_path)
        filename = str(session.get("filename", "research.pdf"))
        metadata = {
            "id": document_id,
            "filename": filename,
            "size_bytes": actual_size,
            "page_count": page_count,
            "chunks_indexed": 0,
            "uploaded_at": datetime.now(timezone.utc).isoformat(),
            "file_path": f"blob:{document_id}",
            "download_url": f"/api/library/pdfs/{document_id}/content",
        }
        try:
            storage.save_document_metadata(document_id, metadata)
        except Exception:
            storage.delete(f"documents/files/{document_id}.pdf")
            raise
        return {
            "message": f"Successfully uploaded '{filename}' to your private PDF library.",
            "original_filename": filename,
            "details": {
                "success": True,
                "page_count": page_count,
                "chunks_indexed": 0,
                "retrieval_mode": "keyword",
                "warnings": ["The PDF will be extracted and indexed when you run research."],
            },
            "file_path": f"blob:{document_id}",
        }
    finally:
        if temp_path:
            temp_path.unlink(missing_ok=True)
        storage.delete_upload_parts(upload_id, part_count)


@app.get("/api/library/pdfs")
def list_uploaded_pdfs(query: str = "", limit: int = 100):
    if len(query) &gt; 200:
        raise HTTPException(status_code=422, detail="Search text is too long.")
    return _storage_or_503().list_documents(query=query.strip(), limit=limit)


@app.get("/api/library/pdfs/{file_id}/content")
def open_uploaded_pdf(file_id: str):
    storage = _storage_or_503()
    metadata = storage.get_document_metadata(file_id)
    if not metadata:
        raise HTTPException(status_code=404, detail="PDF not found.")

    try:
        from vercel.blob import sync as blob
        download_context = blob.stream_blob(
            f"documents/files/{file_id}.pdf", access="private"
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail="The private PDF could not be opened.") from exc

    def content_stream():
        try:
            with download_context as download:
                for chunk in download:
                    yield chunk
        except Exception:
            logger.exception("Private PDF streaming failed for %s.", file_id)

    filename = re.sub(r"[\r\n\"\\]", "_", str(metadata.get("filename", "research.pdf")))
    return StreamingResponse(
        content_stream(),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


@app.delete("/api/library/pdfs/{file_id}")
def delete_uploaded_pdf(file_id: str):
    deleted = _storage_or_503().delete_document(file_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="PDF not found.")
    return {"deleted": True, "id": file_id, "metadata_deleted": True}


@app.post("/api/research/export")
def export_research_report(request_data: ExportReportRequest):
    fmt = request_data.format.strip().lower()
    report = request_data.report
    if fmt in {"markdown", "md"}:
        content = backend.ReportGenerator.to_markdown(report)
        return Response(
            content=content,
            media_type="text/markdown",
            headers={"Content-Disposition": 'attachment; filename="research_report.md"'},
        )
    if fmt == "html":
        content = backend.ReportGenerator.to_html(report)
        return Response(
            content=content,
            media_type="text/html",
            headers={"Content-Disposition": 'attachment; filename="research_report.html"'},
        )
    if fmt == "pdf":
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(prefix="ara-export-", suffix=".pdf", delete=False) as handle:
                temp_path = Path(handle.name)
            backend.ReportGenerator.to_pdf(report, str(temp_path))
            content = temp_path.read_bytes()
            return Response(
                content=content,
                media_type="application/pdf",
                headers={"Content-Disposition": 'attachment; filename="research_report.pdf"'},
            )
        except RuntimeError as exc:
            logger.warning("PDF export cannot find a supported Unicode font: %s", exc)
            raise HTTPException(
                status_code=503,
                detail="PDF export is unavailable in this runtime because a supported Unicode font is missing.",
            ) from exc
        finally:
            if temp_path:
                temp_path.unlink(missing_ok=True)
    raise HTTPException(status_code=400, detail="Choose markdown, html, or pdf export.")


@app.post("/api/research/verify")
def verify_research_report(report: backend.ResearchReport):
    return backend.agent.verifier.verify_report(report)
