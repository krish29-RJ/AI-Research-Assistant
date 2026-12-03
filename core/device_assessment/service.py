"""Orchestrate a local-only hardware and Ollama assessment."""

from .collector import collect_hardware_snapshot
from .compatibility import assess_compatibility
from .model_catalog import recommend_models
from .ollama_probe import probe_ollama


def apply_runtime_policy(*, snapshot=None, ollama_clients=(), searxng_runtime=None) -> dict:
    """Apply conservative hardware-derived limits to app-owned runtime clients."""
    hardware = snapshot or collect_hardware_snapshot()
    compatibility = assess_compatibility(hardware)
    policy = dict(compatibility["suggested_runtime_policy"])

    for client in ollama_clients:
        client.num_ctx = policy["ollama_context_tokens"]

    if searxng_runtime is not None:
        searxng_runtime.configure_worker_threads(
            policy["suggested_searxng_threads"]
        )

    return {
        "hardware": hardware,
        "compatibility": compatibility,
        "policy": policy,
    }


def collect_device_assessment() -> dict:
    hardware = collect_hardware_snapshot()
    compatibility = assess_compatibility(hardware)
    ollama = probe_ollama()
    recommendations = recommend_models(
        compatibility["profile"],
        hardware.available_memory_bytes,
        supported_platform=bool(compatibility["supported_os"] and compatibility["supported_architecture"]),
        free_disk_bytes=hardware.free_disk_bytes,
    )
    installed_names = {
        item.get("name") for item in ollama.get("installed_models", []) if isinstance(item, dict)
    }
    for candidate in recommendations:
        if candidate.ollama_tag in installed_names:
            candidate.already_installed = True
            candidate.download_required = False
            candidate.recommendation = "already_installed"
            candidate.reason = "This exact model is already installed. No download is needed; benchmark it before using it."
    return {
        "hardware": hardware.model_dump(mode="json"),
        "compatibility": compatibility,
        "ollama": ollama,
        "model_recommendations": [item.model_dump() for item in recommendations],
        "privacy": {
            "collection": "Local device information is collected by this application on this device.",
            "network": "The assessment contacts only the Ollama service on localhost; it does not upload hardware details.",
        },
    }
