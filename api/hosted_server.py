"""Small hosted API for the static web edition; local desktop API remains unchanged."""

from __future__ import annotations

import os
import re
import threading
import time
from collections import deque
from typing import Literal
from urllib.parse import quote

import requests
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator

ACCOUNT_ID = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
API_TOKEN = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
MODEL = os.getenv("CLOUDFLARE_MODEL", "@cf/ibm-granite/granite-4.0-h-micro").strip()
CLOUDFLARE_TIMEOUT_SECONDS = 45
MAX_MESSAGES = 12
MAX_TOTAL_CHARS = 24_000
MAX_OUTPUT_TOKENS = 512
RATE_LIMIT_REQUESTS = 20
RATE_LIMIT_WINDOW_SECONDS = 60

_origins = [
    item.strip()
    for item in os.getenv("CORS_ALLOW_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
    if item.strip()
]

app = FastAPI(
    title="AI Research Assistant Hosted API",
    version="0.1.0",
    description="Hosted inference gateway for the static web application.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
    max_age=600,
)

_rate_lock = threading.Lock()
_recent_requests: deque[float] = deque()


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1, max_length=12_000)

    @field_validator("content")
    @classmethod
    def content_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Message content cannot be blank")
        return value


class GenerateRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=MAX_MESSAGES)
    max_tokens: int = Field(default=384, ge=1, le=MAX_OUTPUT_TOKENS)
    temperature: float = Field(default=0.2, ge=0, le=1)

    @field_validator("messages")
    @classmethod
    def validate_message_size(cls, messages: list[ChatMessage]) -> list[ChatMessage]:
        if not any(message.role == "user" for message in messages):
            raise ValueError("At least one user message is required")
        if sum(len(message.content) for message in messages) > MAX_TOTAL_CHARS:
            raise ValueError("Combined message content exceeds the request limit")
        return messages


def _check_rate_limit() -> None:
    now = time.monotonic()
    with _rate_lock:
        while _recent_requests and now - _recent_requests[0] >= RATE_LIMIT_WINDOW_SECONDS:
            _recent_requests.popleft()
        if len(_recent_requests) >= RATE_LIMIT_REQUESTS:
            raise HTTPException(status_code=429, detail="Demo inference rate limit reached. Try again shortly.")
        _recent_requests.append(now)


def _cloudflare_url() -> str:
    if not re.fullmatch(r"[0-9a-fA-F]{32}", ACCOUNT_ID):
        raise HTTPException(status_code=503, detail="Hosted AI is not configured: account ID is missing or invalid.")
    if not API_TOKEN:
        raise HTTPException(status_code=503, detail="Hosted AI is not configured: API token is missing.")
    if not MODEL or len(MODEL) > 160:
        raise HTTPException(status_code=503, detail="Hosted AI model configuration is invalid.")
    safe_model = quote(MODEL, safe="@/-")
    return f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT_ID}/ai/run/{safe_model}"


@app.get("/healthz")
def healthz() -> dict:
    """Render health check; never returns secrets or account identifiers."""
    return {"status": "ok", "service": "ai-research-assistant-hosted-api"}


@app.get("/api/ai/status")
def ai_status() -> dict:
    return {
        "provider": "cloudflare-workers-ai",
        "configured": bool(ACCOUNT_ID and API_TOKEN),
        "model": MODEL,
    }


@app.post("/api/ai/generate")
def generate(request: Request, body: GenerateRequest) -> dict:
    """Forward bounded chat input to Workers AI; credentials remain server-side."""
    origin = request.headers.get("origin")
    if origin and origin not in _origins:
        raise HTTPException(status_code=403, detail="Origin is not allowed.")
    _check_rate_limit()
    url = _cloudflare_url()
    payload = {
        "messages": [message.model_dump() for message in body.messages],
        "max_tokens": body.max_tokens,
        "temperature": body.temperature,
    }
    try:
        response = requests.post(
            url,
            headers={"Authorization": f"Bearer {API_TOKEN}", "Content-Type": "application/json"},
            json=payload,
            timeout=CLOUDFLARE_TIMEOUT_SECONDS,
        )
    except requests.Timeout as exc:
        raise HTTPException(status_code=504, detail="Workers AI request timed out.") from exc
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail="Could not reach Workers AI.") from exc

    try:
        data = response.json()
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="Workers AI returned an invalid response.") from exc

    if response.status_code >= 400 or not data.get("success", False):
        # Do not return provider payloads that might include internal diagnostics.
        raise HTTPException(status_code=502, detail="Workers AI rejected the inference request.")
    result = data.get("result")
    answer = result.get("response") if isinstance(result, dict) else None
    if not isinstance(answer, str) or not answer.strip():
        raise HTTPException(status_code=502, detail="Workers AI returned no text response for this model.")
    return {"response": answer, "model": MODEL, "provider": "cloudflare-workers-ai"}
