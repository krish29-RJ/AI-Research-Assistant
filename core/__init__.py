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
from .verification import ClaimVerifier
from .report_generator import ReportGenerator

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
    "ClaimVerifier",
    "ReportGenerator",
]
