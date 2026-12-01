"""Read-only probes of an Ollama instance bound to the local machine."""

import json
import os
from urllib.error import URLError, HTTPError
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from typing import Any


class OllamaProbeError(RuntimeError):
    pass


def _local_base_url() -> str:
    base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
    parsed = urlparse(base_url)
    if parsed.scheme != "http" or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise OllamaProbeError("Device assessment only permits an Ollama service on localhost.")
    if parsed.username or parsed.password:
        raise OllamaProbeError("Credentials are not supported in the local Ollama URL.")
    return base_url


def _request_json(path: str, method: str = "GET", payload: dict[str, Any] | None = None, timeout: float = 1.5) -> dict[str, Any]:
    base_url = _local_base_url()
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    request = Request(f"{base_url}{path}", data=data, headers=headers, method=method)
    try:
        with urlopen(request, timeout=timeout) as response:
            decoded = json.loads(response.read().decode("utf-8"))
            return decoded if isinstance(decoded, dict) else {}
    except HTTPError as exc:
        raise OllamaProbeError(f"Ollama returned HTTP {exc.code} for {path}.") from exc
    except (URLError, TimeoutError, OSError, ValueError) as exc:
        raise OllamaProbeError(f"Ollama is not reachable on localhost: {exc}") from exc


def probe_ollama() -> dict[str, Any]:
    """List installed and loaded models. Does not pull, load or unload a model."""
    result: dict[str, Any] = {
        "online": False,
        "version": None,
        "installed_models": [],
        "loaded_models": [],
        "note": "Read-only local check; no model was downloaded or loaded.",
    }
    try:
        version_data = _request_json("/api/version")
        tags_data = _request_json("/api/tags")
        result["version"] = version_data.get("version")
        for model in tags_data.get("models", []) if isinstance(tags_data.get("models"), list) else []:
            if not isinstance(model, dict):
                continue
            details = model.get("details") if isinstance(model.get("details"), dict) else {}
            show_data: dict[str, Any] = {}
            if not details.get("parameter_size") or not details.get("quantization_level"):
                try:
                    show_data = _request_json(
                        "/api/show", method="POST", payload={"model": model.get("name")}, timeout=3.0
                    )
                    shown_details = show_data.get("details")
                    if isinstance(shown_details, dict):
                        details = {**details, **shown_details}
                except OllamaProbeError:
                    pass
            model_info = show_data.get("model_info") if isinstance(show_data.get("model_info"), dict) else {}
            context_length = next(
                (value for key, value in model_info.items() if str(key).endswith(".context_length")),
                None,
            )
            result["installed_models"].append({
                "name": model.get("name"),
                "size_bytes": model.get("size"),
                "parameter_size": details.get("parameter_size"),
                "quantization_level": details.get("quantization_level"),
                "family": details.get("family"),
                "format": details.get("format"),
                "runner": details.get("runner"),
                "context_length": context_length,
                "metadata_available": bool(details.get("parameter_size") or details.get("quantization_level") or context_length),
            })
        try:
            ps_data = _request_json("/api/ps")
            result["loaded_models"] = [
                {
                    "name": model.get("name"),
                    "size_bytes": model.get("size"),
                    "size_vram_bytes": model.get("size_vram"),
                }
                for model in ps_data.get("models", [])
                if isinstance(model, dict)
            ]
        except OllamaProbeError:
            result["loaded_models"] = []
            result["loaded_models_note"] = "Could not read currently loaded models."
        result["online"] = True
    except OllamaProbeError as exc:
        result["error"] = str(exc)
    return result
