"""Conservative hardware profile and platform compatibility rules."""

from .models import HardwareSnapshot

GB = 1024 ** 3


def profile_for_memory(total_memory_bytes: int) -> tuple[str, str]:
    if total_memory_bytes <= 0:
        return "unknown", "Hardware memory could not be read."
    if total_memory_bytes < 4 * GB:
        return "below_minimum", "Below the initial 4 GB target; full local AI research is not recommended."
    if total_memory_bytes < 8 * GB:
        return "ultra_low", "Experimental profile; use only the smallest tested model and reduced workloads."
    if total_memory_bytes < 16 * GB:
        return "entry", "Entry-level profile; use a small model, short context and sequential jobs."
    if total_memory_bytes < 32 * GB:
        return "standard", "Standard profile; recommended starting point for local research."
    return "high_performance", "High-performance profile; larger models may be suitable after benchmarking."


def assess_compatibility(snapshot: HardwareSnapshot) -> dict:
    os_name = snapshot.os_name.lower()
    supported_os = any(name in os_name for name in ("macos", "windows", "linux", "ubuntu", "debian", "fedora"))
    architecture = snapshot.architecture.lower()
    supported_architecture = architecture in {"x86_64", "amd64", "aarch64", "arm64"}
    profile, explanation = profile_for_memory(snapshot.total_memory_bytes)

    if not supported_os or not supported_architecture:
        status = "unsupported"
    elif profile in {"unknown", "below_minimum"}:
        status = "limited"
    elif profile == "ultra_low":
        status = "experimental"
    else:
        status = "supported"

    notes = [explanation]
    if not supported_os:
        notes.append("This operating system is not in the current desktop support target.")
    if not supported_architecture:
        notes.append("A supported 64-bit CPU architecture was not detected.")
    if snapshot.available_memory_bytes and snapshot.available_memory_bytes < 2 * GB:
        notes.append("Less than 2 GB of memory is currently available; close other apps before model setup.")
    if snapshot.free_disk_bytes and snapshot.free_disk_bytes < 5 * GB:
        notes.append("Less than 5 GB of disk space is free; model downloads may not fit.")

    # These limits describe what the current implementation really supports.
    # Research runs and PDF downloads remain sequential because the agent keeps
    # mutable per-run state and provider HTTP requests are serialized.
    runtime_policy = {
        "below_minimum": {"ollama_context_tokens": 2048, "max_parallel_local_jobs": 1, "suggested_searxng_threads": 1, "max_parallel_page_fetches": 1},
        "ultra_low": {"ollama_context_tokens": 2048, "max_parallel_local_jobs": 1, "suggested_searxng_threads": 1, "max_parallel_page_fetches": 1},
        "entry": {"ollama_context_tokens": 4096, "max_parallel_local_jobs": 1, "suggested_searxng_threads": 2, "max_parallel_page_fetches": 1},
        "standard": {"ollama_context_tokens": 8192, "max_parallel_local_jobs": 1, "suggested_searxng_threads": 4, "max_parallel_page_fetches": 1},
        "high_performance": {"ollama_context_tokens": 12288, "max_parallel_local_jobs": 1, "suggested_searxng_threads": 6, "max_parallel_page_fetches": 1},
        "unknown": {"ollama_context_tokens": 2048, "max_parallel_local_jobs": 1, "suggested_searxng_threads": 1, "max_parallel_page_fetches": 1},
    }[profile].copy()

    # Total RAM establishes the profile, but currently available RAM can only
    # reduce resource use. Unknown availability is treated conservatively.
    available_gb = snapshot.available_memory_bytes / GB
    if available_gb < 4:
        available_context_cap, available_thread_cap = 2048, 1
    elif available_gb < 8:
        available_context_cap, available_thread_cap = 4096, 2
    else:
        available_context_cap, available_thread_cap = 12288, 6
    runtime_policy["ollama_context_tokens"] = min(
        runtime_policy["ollama_context_tokens"], available_context_cap
    )
    runtime_policy["suggested_searxng_threads"] = min(
        runtime_policy["suggested_searxng_threads"], available_thread_cap
    )

    return {
        "status": status,
        "profile": profile,
        "profile_label": {
            "below_minimum": "Below minimum",
            "ultra_low": "Plan 1 — Ultra Low",
            "entry": "Plan 2 — Entry Level",
            "standard": "Plan 3 — Standard",
            "high_performance": "Plan 4 — High Performance",
            "unknown": "Unknown",
        }.get(profile, "Unknown"),
        "supported_os": supported_os,
        "supported_architecture": supported_architecture,
        "full_local_ai_target_met": snapshot.total_memory_bytes >= 8 * GB and supported_os and supported_architecture,
        "suggested_runtime_policy": runtime_policy,
        "runtime_policy_note": (
            "Ollama context and app-managed SearXNG worker limits are applied from the "
            "hardware snapshot captured when the backend starts; restart the backend to refresh them. "
            "Research subtasks and PDF extraction remain sequential within each run; the API "
            "serializes runs within its backend process. Separate CLI processes are not globally "
            "serialized. Low available memory reduces context and worker limits. An independently "
            "running SearXNG service is not reconfigured."
        ),
        "notes": notes,
    }
