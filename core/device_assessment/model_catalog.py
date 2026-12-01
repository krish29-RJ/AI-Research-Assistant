"""Initial Ollama model candidates; real fit must be confirmed by benchmarking."""

from .compatibility import GB
from .models import ModelCandidate

# Tags and approximate download ranges are maintained against the Ollama library.
# Memory thresholds are conservative product heuristics, not vendor guarantees.
MODEL_CATALOG = (
    {
        "name": "Qwen 3.5 0.8B",
        "tag": "qwen3.5:0.8b",
        "parameters": "0.8B",
        "download": "1.2–1.3 GB",
        "minimum_available_gb": 1.8,
        "minimum_free_disk_gb": 4.0,
        "profiles": {"ultra_low", "entry", "standard", "high_performance"},
    },
    {
        "name": "Qwen 3.5 2B",
        "tag": "qwen3.5:2b",
        "parameters": "2B",
        "download": "2.7–3.1 GB",
        "minimum_available_gb": 4.5,
        "minimum_free_disk_gb": 6.0,
        "profiles": {"entry", "standard", "high_performance"},
    },
    {
        "name": "Qwen 3.5 4B",
        "tag": "qwen3.5:4b",
        "parameters": "4B",
        "download": "3.3–4.0 GB",
        "minimum_available_gb": 7.0,
        "minimum_free_disk_gb": 7.0,
        "profiles": {"standard", "high_performance"},
    },
    {
        "name": "Qwen 3.5 9B",
        "tag": "qwen3.5:9b",
        "parameters": "9B",
        "download": "6.6–7.6 GB",
        "minimum_available_gb": 12.0,
        "minimum_free_disk_gb": 10.0,
        "profiles": {"high_performance"},
    },
)


def recommend_models(
    profile: str,
    available_memory_bytes: int,
    supported_platform: bool = True,
    free_disk_bytes: int = 0,
) -> list[ModelCandidate]:
    if not supported_platform or profile in {"unknown", "below_minimum"}:
        return []

    available_gb = max(0.0, available_memory_bytes / GB)
    free_disk_gb = max(0.0, free_disk_bytes / GB)
    eligible = [
        item for item in MODEL_CATALOG
        if profile in item["profiles"]
        and available_gb >= item["minimum_available_gb"]
        and free_disk_gb >= item["minimum_free_disk_gb"]
    ]

    if not eligible:
        return []

    recommendations: list[ModelCandidate] = []
    for index, item in enumerate(eligible):
        if index == len(eligible) - 1:
            recommendation = "recommended"
            reason = "Largest initial candidate that meets the current free-memory heuristic; benchmark before relying on it."
        else:
            recommendation = "smaller_alternative"
            reason = "Smaller model option that leaves more memory for the operating system and other local services."
        recommendations.append(ModelCandidate(
            name=item["name"],
            ollama_tag=item["tag"],
            parameter_count=item["parameters"],
            approximate_download_size=item["download"],
            minimum_available_memory_gb=item["minimum_available_gb"],
            minimum_free_disk_gb=item["minimum_free_disk_gb"],
            recommendation=recommendation,
            reason=reason,
            benchmark_required=True,
        ))
    return recommendations
