"""Explicit, small inference benchmark for an already-installed local Ollama model."""

import time
from typing import Any

from .ollama_probe import OllamaProbeError, _request_json


class ModelNotInstalledError(ValueError):
    pass


def benchmark_local_model(model_name: str, num_predict: int = 32) -> dict[str, Any]:
    if not model_name or len(model_name) > 160 or any(char in model_name for char in "\r\n"):
        raise ValueError("A valid installed model name is required.")
    if not 8 <= num_predict <= 64:
        raise ValueError("num_predict must be between 8 and 64.")

    tags = _request_json("/api/tags")
    installed = {
        item.get("name") for item in tags.get("models", []) if isinstance(item, dict)
    }
    if model_name not in installed:
        raise ModelNotInstalledError("That model is not installed. Benchmarking never downloads models.")

    payload = {
        "model": model_name,
        "prompt": "Reply with exactly: BENCHMARK_OK",
        "stream": False,
        # Thinking tokens can consume a small benchmark's entire token budget.
        # Disable thinking so this test measures usable response generation.
        "think": False,
        "options": {"num_predict": num_predict, "num_ctx": 2048, "temperature": 0},
    }
    started = time.perf_counter()
    result = _request_json("/api/generate", method="POST", payload=payload, timeout=180.0)
    elapsed = time.perf_counter() - started
    response_text = result.get("response")
    if not isinstance(response_text, str) or not response_text.strip():
        raise OllamaProbeError("Ollama completed the benchmark without returning response text.")

    eval_count = int(result.get("eval_count") or 0)
    eval_duration_ns = int(result.get("eval_duration") or 0)
    tokens_per_second = (eval_count / (eval_duration_ns / 1_000_000_000)) if eval_duration_ns > 0 else None

    return {
        "model": model_name,
        "prompt_tokens": int(result.get("prompt_eval_count") or 0),
        "generated_tokens": eval_count,
        "generation_seconds": round(eval_duration_ns / 1_000_000_000, 3) if eval_duration_ns else None,
        "total_seconds": round(elapsed, 3),
        "tokens_per_second": round(tokens_per_second, 2) if tokens_per_second is not None else None,
        "load_seconds": round(int(result.get("load_duration") or 0) / 1_000_000_000, 3),
        "note": "Small local inference test only; performance varies with context, workload, thermal state and other running apps.",
    }
