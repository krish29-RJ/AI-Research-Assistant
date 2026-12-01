"""Approved local Ollama model downloads with progress and resumable cancel.

All bytes are downloaded by the user's local Ollama daemon. This manager
streams Ollama's progress events, never downloads model blobs itself, and
relies on Ollama's SHA-256 layer verification before reporting success.
"""

from __future__ import annotations

import json
import re
import shutil
import threading
import uuid
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from core.device_assessment.collector import collect_hardware_snapshot
from core.device_assessment.compatibility import profile_for_memory
from core.device_assessment.model_catalog import MODEL_CATALOG
from core.ollama_runtime.manager import OllamaRuntimeError, _api_url


class ModelDownloadError(RuntimeError):
    """Raised when a model download request is invalid or cannot be started."""


_SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


def _format_gb(value: int) -> float:
    return round(value / (1024 ** 3), 2)


class OllamaModelManager:
    """Manage one user-approved Ollama pull at a time."""

    def __init__(
        self,
        *,
        environ: Mapping[str, str] | None = None,
        opener: Callable[..., Any] = urlopen,
        storage_dir: str | Path | None = None,
        thread_factory: Callable[..., threading.Thread] = threading.Thread,
        request_timeout: float = 30.0,
        hardware_probe: Callable[[], Any] = collect_hardware_snapshot,
    ) -> None:
        import os

        self.environ = dict(os.environ if environ is None else environ)
        self._opener = opener
        self._thread_factory = thread_factory
        self.request_timeout = request_timeout
        self._hardware_probe = hardware_probe
        self._storage_dir_override = Path(storage_dir).expanduser() if storage_dir else None
        self._lock = threading.RLock()
        self._cancel_event = threading.Event()
        self._response: Any | None = None
        self._thread: threading.Thread | None = None
        self._job: dict[str, Any] | None = None

    def _base_url(self) -> str:
        try:
            return _api_url(self.environ)
        except OllamaRuntimeError as exc:
            raise ModelDownloadError(str(exc)) from exc

    def _request_json(
        self,
        path: str,
        *,
        method: str = "GET",
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        request = Request(
            f"{self._base_url()}{path}",
            data=data,
            headers=headers,
            method=method,
        )
        try:
            with self._opener(request, timeout=self.request_timeout) as response:
                result = json.loads(response.read().decode("utf-8"))
            if not isinstance(result, dict):
                raise ModelDownloadError("Ollama returned an invalid JSON response.")
            return result
        except HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", errors="replace")[:400]
            except Exception:
                pass
            raise ModelDownloadError(f"Ollama returned HTTP {exc.code}: {detail}") from exc
        except (URLError, TimeoutError, OSError, ValueError) as exc:
            if isinstance(exc, ModelDownloadError):
                raise
            raise ModelDownloadError(f"Could not communicate with local Ollama: {exc}") from exc

    def storage_directory(self) -> Path:
        """Best-effort location for the daemon's local model store."""
        if self._storage_dir_override is not None:
            return self._storage_dir_override.expanduser().resolve()
        configured = self.environ.get("OLLAMA_MODELS")
        if configured:
            return Path(configured).expanduser().resolve()
        home = Path(self.environ.get("HOME") or Path.home())
        return (home / ".ollama" / "models").resolve()

    def _storage_free_bytes(self) -> tuple[int, str]:
        location = self.storage_directory()
        probe = location
        while not probe.exists() and probe != probe.parent:
            probe = probe.parent
        try:
            return int(shutil.disk_usage(probe).free), str(location)
        except OSError as exc:
            raise ModelDownloadError(f"Could not check free disk space for {location}: {exc}") from exc

    @staticmethod
    def _catalogue_entry(model: str) -> dict[str, Any]:
        for item in MODEL_CATALOG:
            if item["tag"] == model:
                return item
        raise ModelDownloadError("This model is not in the application's approved model catalogue.")

    def catalogue(self) -> dict[str, Any]:
        """Return known models, installed models and available local storage."""
        free_bytes, storage_path = self._storage_free_bytes()
        hardware = self._hardware_probe()
        total_memory_bytes = int(getattr(hardware, "total_memory_bytes", 0) or 0)
        available_memory_bytes = int(getattr(hardware, "available_memory_bytes", 0) or 0)
        profile, _ = profile_for_memory(total_memory_bytes)
        try:
            tags = self._request_json("/api/tags")
            installed = tags.get("models", [])
            if not isinstance(installed, list):
                installed = []
        except ModelDownloadError as exc:
            installed = []
            api_error = str(exc)
        else:
            api_error = None

        installed_by_name = {
            item.get("name"): item
            for item in installed
            if isinstance(item, dict) and isinstance(item.get("name"), str)
        }
        models = []
        for item in MODEL_CATALOG:
            model = installed_by_name.get(item["tag"])
            models.append({
                "name": item["name"],
                "tag": item["tag"],
                "parameter_count": item["parameters"],
                "approximate_download_size": item["download"],
                "minimum_available_memory_gb": item["minimum_available_gb"],
                "minimum_free_disk_gb": item["minimum_free_disk_gb"],
                "minimum_available_memory_gb": item["minimum_available_gb"],
                "profiles": sorted(item["profiles"]),
                "recommended_for_current_device": (
                    profile in item["profiles"]
                    and available_memory_bytes >= int(float(item["minimum_available_gb"]) * (1024 ** 3))
                ),
                "installed": model is not None,
                "installed_size_bytes": model.get("size") if model else None,
                "digest": model.get("digest") if model else None,
                "already_installed": model is not None,
            })
        return {
            "models": models,
            "installed_models": installed,
            "storage_path": storage_path,
            "free_disk_bytes": free_bytes,
            "free_disk_gb": _format_gb(free_bytes),
            "available_memory_bytes": available_memory_bytes,
            "available_memory_gb": _format_gb(available_memory_bytes),
            "hardware_profile": profile,
            "ollama_api_online": api_error is None,
            "ollama_error": api_error,
        }

    def start_pull(self, model: str, *, approved: bool) -> dict[str, Any]:
        """Start a user-approved pull from the Ollama library."""
        if approved is not True:
            raise ModelDownloadError("Explicit user approval is required before downloading a model.")
        item = self._catalogue_entry(model)
        with self._lock:
            if self._job and self._job.get("state") in {"starting", "downloading", "verifying", "cancelling"}:
                raise ModelDownloadError("Another model download is already in progress.")

            tags = self._request_json("/api/tags")
            installed = tags.get("models", [])
            for existing in installed if isinstance(installed, list) else []:
                if isinstance(existing, dict) and existing.get("name") == model:
                    return {
                        "action": "already_installed",
                        "model": model,
                        "installed": True,
                        "message": "This model is already installed. No download is needed.",
                        "digest": existing.get("digest"),
                    }

            hardware = self._hardware_probe()
            total_memory_bytes = int(getattr(hardware, "total_memory_bytes", 0) or 0)
            available_memory_bytes = int(getattr(hardware, "available_memory_bytes", 0) or 0)
            profile, _ = profile_for_memory(total_memory_bytes)
            required_memory_bytes = int(float(item["minimum_available_gb"]) * (1024 ** 3))
            if profile not in item["profiles"] or available_memory_bytes < required_memory_bytes:
                raise ModelDownloadError(
                    f"This device does not currently meet the memory requirements for {model}. "
                    f"It requires the {', '.join(sorted(item['profiles']))} profile and at least "
                    f"{item['minimum_available_gb']} GB of available RAM; "
                    f"this device currently has {_format_gb(available_memory_bytes)} GB available. "
                    "Run the device assessment and choose a smaller model if needed."
                )

            free_bytes, storage_path = self._storage_free_bytes()
            required_bytes = int(float(item["minimum_free_disk_gb"]) * (1024 ** 3))
            if free_bytes < required_bytes:
                raise ModelDownloadError(
                    f"Not enough free disk space in {storage_path}. "
                    f"This model requires at least {item['minimum_free_disk_gb']} GB free; "
                    f"only {_format_gb(free_bytes)} GB is available."
                )

            job_id = uuid.uuid4().hex
            self._cancel_event = threading.Event()
            self._response = None
            self._job = {
                "job_id": job_id,
                "model": model,
                "state": "starting",
                "status": "Preparing local Ollama download…",
                "digest": None,
                "completed_bytes": 0,
                "total_bytes": None,
                "layer_progress_percent": None,
                "verification": "pending",
                "installed": False,
                "error": None,
                "started_at": None,
                "updated_at": None,
                "storage_path": storage_path,
                "estimated_download_size": item["download"],
            }
            self._thread = self._thread_factory(
                target=self._pull_worker,
                args=(job_id, model),
                name=f"ollama-pull-{job_id[:8]}",
                daemon=True,
            )
            self._thread.start()
            return {"action": "started", "job": self.job_status(job_id)}

    def job_status(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            if self._job is None or self._job.get("job_id") != job_id:
                raise ModelDownloadError("Model download job was not found.")
            return dict(self._job)

    def current_job(self) -> dict[str, Any] | None:
        with self._lock:
            return dict(self._job) if self._job else None

    def cancel(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            if self._job is None or self._job.get("job_id") != job_id:
                raise ModelDownloadError("Model download job was not found.")
            if self._job.get("state") in {"completed", "cancelled", "failed"}:
                return dict(self._job)
            self._job["state"] = "cancelling"
            self._job["status"] = "Cancelling download. Ollama can resume these layers if you request this model again."
            self._cancel_event.set()
            response = self._response
            if response is not None:
                try:
                    response.close()
                except Exception:
                    pass
            return dict(self._job)

    def shutdown(self, timeout: float = 3.0) -> None:
        """Request cancellation if the backend is exiting during a pull."""
        job = self.current_job()
        if job and job.get("state") in {"starting", "downloading", "verifying", "cancelling"}:
            self.cancel(job["job_id"])
            thread = self._thread
            if thread is not None and thread.is_alive():
                thread.join(timeout=max(0.0, timeout))

    def _update(self, job_id: str, **changes: Any) -> None:
        with self._lock:
            if self._job is None or self._job.get("job_id") != job_id:
                return
            self._job.update(changes)

    def _pull_worker(self, job_id: str, model: str) -> None:
        import datetime

        def now() -> str:
            return datetime.datetime.now(datetime.timezone.utc).isoformat()

        sha_verification_seen = False
        success_seen = False
        try:
            request = Request(
                f"{self._base_url()}/api/pull",
                data=json.dumps({"model": model, "stream": True}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self._opener(request, timeout=self.request_timeout) as response:
                with self._lock:
                    self._response = response
                self._update(job_id, state="downloading", status="Connected to local Ollama; downloading model layers…", started_at=now(), updated_at=now())
                for raw_line in response:
                    if self._cancel_event.is_set():
                        break
                    if not raw_line.strip():
                        continue
                    try:
                        event = json.loads(raw_line.decode("utf-8") if isinstance(raw_line, bytes) else raw_line)
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        continue
                    if not isinstance(event, dict):
                        continue
                    status = str(event.get("status") or "Downloading model…")
                    if event.get("error"):
                        raise ModelDownloadError(str(event["error"]))
                    if "verifying sha256 digest" in status.lower():
                        sha_verification_seen = True
                        state = "verifying"
                    else:
                        state = "downloading"
                    total = event.get("total")
                    completed = event.get("completed")
                    try:
                        total_value = int(total) if total is not None else None
                        completed_value = int(completed) if completed is not None else 0
                    except (TypeError, ValueError):
                        total_value, completed_value = None, 0
                    progress = None
                    if total_value and total_value > 0 and completed_value >= 0:
                        progress = round(min(100.0, completed_value / total_value * 100.0), 1)
                    digest = event.get("digest")
                    changes: dict[str, Any] = {
                        "state": state,
                        "status": status,
                        "completed_bytes": completed_value,
                        "total_bytes": total_value,
                        "layer_progress_percent": progress,
                        "updated_at": now(),
                    }
                    if isinstance(digest, str):
                        changes["digest"] = digest
                    self._update(job_id, **changes)
                    if status.lower() == "success":
                        success_seen = True
                        break

            if self._cancel_event.is_set():
                self._update(job_id, state="cancelled", status="Download paused. Ollama can resume downloaded layers on the next request.", updated_at=now())
                return
            if not success_seen:
                raise ModelDownloadError("Ollama closed the download stream before confirming success.")

            tags = self._request_json("/api/tags")
            installed = tags.get("models", [])
            record = next((entry for entry in installed if isinstance(entry, dict) and entry.get("name") == model), None) if isinstance(installed, list) else None
            digest = record.get("digest") if record else None
            if not record:
                raise ModelDownloadError("Ollama reported success, but the model was not present in the local model list afterward.")
            if not sha_verification_seen or not isinstance(digest, str) or not _SHA256_RE.fullmatch(digest):
                raise ModelDownloadError("The model was installed, but the final SHA-256 verification could not be confirmed through the Ollama API. Review Ollama logs before using it.")
            self._update(
                job_id,
                state="completed",
                status="Model downloaded and Ollama SHA-256 verification completed.",
                verification="verified_by_ollama",
                installed=True,
                final_digest=digest,
                installed_size_bytes=record.get("size"),
                layer_progress_percent=100.0,
                updated_at=now(),
            )
        except Exception as exc:
            if self._cancel_event.is_set():
                self._update(job_id, state="cancelled", status="Download paused. Ollama can resume downloaded layers on the next request.", updated_at=now())
            else:
                self._update(job_id, state="failed", status="Model download failed.", error=str(exc), updated_at=now())
        finally:
            with self._lock:
                self._response = None
                if self._job and self._job.get("job_id") == job_id:
                    self._job["updated_at"] = now()

