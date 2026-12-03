"""
Core Data Schemas for the Research Agent.
Provides standardized models across agent orchestration, Deekshith's verification pipeline,
and Pranav's Flutter UI report rendering, fully compatible with Ripunjay's ToolResult and Paper models.
"""

from typing import List, Dict, Optional, Any
from enum import Enum
from pydantic import BaseModel, Field
import time


class ResearchMode(str, Enum):
    ONLINE = "online"                # Web APIs (arXiv + Crossref)
    OFFLINE_MAC = "offline_mac"      # Local PDF extraction and page-referenced analysis
    HYBRID = "hybrid"                # Combines local PDFs and online scientific indexes


class AgentStepStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    SUCCESS = "success"
    RETRY = "retry"
    FAILED = "failed"


class SubTask(BaseModel):
    task_id: str
    goal: str
    tool_name: str
    query: str
    status: AgentStepStatus = AgentStepStatus.PENDING
    result_summary: Optional[str] = None
    retry_count: int = 0
    max_retries: int = 2


class Evidence(BaseModel):
    id: str
    source_title: str
    source_type: str  # "web", "arxiv", "crossref", "local_pdf", or "deep_pdf_chunk"
    citation: str     # e.g., "arXiv:2401.1234", "DOI:10.1145/...", "sample.pdf, Page 2"
    excerpt: str      # Exact relevant snippet
    page_number: Optional[int] = None
    page_label: Optional[str] = None
    url: Optional[str] = None
    doi: Optional[str] = None
    publication_type: Optional[str] = None
    relevance_score: float = 1.0


class Claim(BaseModel):
    claim_id: str
    statement: str
    evidence_ids: List[str]
    confidence: float = 0.9  # 0.0 to 1.0
    verification_status: str = "unverified"  # "verified", "conflicting", "insufficient", "unverified"


class ExecutionLog(BaseModel):
    step_number: int
    action: str
    details: Dict[str, Any]
    timestamp: float = Field(default_factory=time.time)


class ResearchReport(BaseModel):
    query: str
    research_topic: Optional[str] = None
    mode: ResearchMode
    status: str = "completed"
    executive_summary: str
    findings: List[str]
    evidence_pool: List[Evidence]
    claims: List[Claim]
    execution_trace: List[ExecutionLog]
    total_sources_consulted: int
    total_retries: int
    provider_notices: List[str] = Field(default_factory=list)
    created_at: float = Field(default_factory=time.time)
    history_id: Optional[str] = None
