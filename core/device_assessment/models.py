"""Typed result models for local device assessment."""

from datetime import datetime, timezone
from typing import Any, Optional

from pydantic import BaseModel, Field


class HardwareSnapshot(BaseModel):
    os_name: str
    os_version: str = "unknown"
    os_release: str = "unknown"
    architecture: str = "unknown"
    cpu_model: Optional[str] = None
    logical_cpu_count: Optional[int] = None
    physical_cpu_count: Optional[int] = None
    total_memory_bytes: int = 0
    available_memory_bytes: int = 0
    memory_available_percent: Optional[float] = None
    total_disk_bytes: int = 0
    free_disk_bytes: int = 0
    gpu_name: Optional[str] = None
    gpu_vendor: Optional[str] = None
    gpu_vram_bytes: Optional[int] = None
    gpu_detection_method: str = "not_detected"
    warnings: list[str] = Field(default_factory=list)
    collected_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ModelCandidate(BaseModel):
    name: str
    ollama_tag: str
    parameter_count: str
    approximate_download_size: str
    minimum_available_memory_gb: float
    minimum_free_disk_gb: float
    recommendation: str
    reason: str
    already_installed: bool = False
    download_required: bool = True
    benchmark_required: bool = True


class DeviceAssessment(BaseModel):
    hardware: HardwareSnapshot
    compatibility: dict[str, Any]
    ollama: dict[str, Any]
    model_recommendations: list[ModelCandidate]
    privacy: dict[str, str] = Field(default_factory=lambda: {
        "collection": "Local device information is collected by this application on this device.",
        "network": "The assessment contacts only the Ollama service on localhost; it does not upload hardware details.",
    })
