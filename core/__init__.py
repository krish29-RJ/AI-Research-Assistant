"""
Core Agent Logic and Backend Module (Shivansh Goel).
"""

from .schemas import (
    ResearchMode,
    ResearchReport,
    SubTask,
    Evidence,
    Claim,
    ExecutionLog,
    AgentStepStatus,
)
from .ollama_client import OllamaClient
from .planner import ResearchPlanner
from .offline_analyzer import OfflinePDFAnalyzer
from .android_bridge import AndroidOnDeviceBridge, AndroidDeviceInfo, AndroidInferenceRequest, AndroidInferenceResponse
from .agent import AutonomousResearchAgent

__all__ = [
    "ResearchMode",
    "ResearchReport",
    "SubTask",
    "Evidence",
    "Claim",
    "ExecutionLog",
    "AgentStepStatus",
    "OllamaClient",
    "ResearchPlanner",
    "OfflinePDFAnalyzer",
    "AndroidOnDeviceBridge",
    "AndroidDeviceInfo",
    "AndroidInferenceRequest",
    "AndroidInferenceResponse",
    "AutonomousResearchAgent",
]
