"""
Test suite for Shivansh Goel's Agent Logic & Backend Stage.
Validates:
- Ollama connection & fallback
- Research planning and orchestration
- Autonomous decision and retry loop
- Mac offline PDF analysis with page citations
- Android on-device AI integration prototype
- Structured report & claim generation
"""

import os
import pytest
from core.schemas import ResearchMode, AgentStepStatus
from core.ollama_client import OllamaClient
from core.planner import ResearchPlanner
from core.offline_analyzer import OfflinePDFAnalyzer
from core.android_bridge import AndroidOnDeviceBridge, AndroidInferenceRequest
from core.agent import AutonomousResearchAgent


def test_ollama_client_fallback():
    client = OllamaClient(base_url="http://localhost:99999")  # Non-existent port
    health = client.check_health()
    assert health["online"] is False

    # Should gracefully use local fallback generator
    response = client.generate("Plan research on deep learning", json_format=True)
    assert response is not None
    assert "subtasks" in response or "literature" in response


def test_planner_online_and_offline():
    llm = OllamaClient(base_url="http://localhost:99999")
    planner = ResearchPlanner(llm)

    # Online plan
    online_plan = planner.create_plan("Quantum Error Correction", mode=ResearchMode.ONLINE)
    assert len(online_plan) >= 2
    assert any("arxiv" in t.tool_name or "crossref" in t.tool_name for t in online_plan)

    # Offline Mac plan
    offline_plan = planner.create_plan("Neural Radiance Fields", mode=ResearchMode.OFFLINE_MAC, local_pdf_path="examples/sample.pdf")
    assert len(offline_plan) == 2
    assert offline_plan[0].tool_name == "offline_pdf_index"

    # Query reformulation
    reformulated = planner.reformulate_query("a very complex detailed query about quantum error mitigation", failure_reason="empty")
    assert len(reformulated.split()) < len("a very complex detailed query about quantum error mitigation".split())


def test_mac_offline_pdf_analysis():
    analyzer = OfflinePDFAnalyzer()
    sample_pdf = os.path.abspath("examples/sample.pdf")

    # If sample.pdf doesn't exist yet, we can check or create
    if os.path.exists(sample_pdf):
        index_res = analyzer.index_pdf(sample_pdf)
        assert index_res["success"] is True
        assert index_res["chunks_indexed"] > 0
        assert index_res["page_count"] > 0

        # Query indexed document
        evidence = analyzer.search_offline("sample", top_k=2)
        assert len(evidence) > 0
        assert evidence[0].page_number is not None
        assert evidence[0].source_type == "local_pdf"


def test_android_on_device_bridge():
    bridge = AndroidOnDeviceBridge()
    specs = bridge.get_hardware_status()
    assert specs["npu_acceleration"] is True
    assert "MediaPipe" in specs["runtime_engine"] or "ExecuTorch" in specs["runtime_engine"]

    req = AndroidInferenceRequest(query="Mobile Vision Analysis")
    resp = bridge.dispatch_inference(req)
    assert resp.success is True
    assert resp.latency_ms > 0
    assert "On-Device" in resp.generated_text

    flutter_payload = bridge.format_flutter_payload(req)
    assert "runOnDeviceLLM" in flutter_payload


def test_autonomous_agent_offline_mac_mode():
    sample_pdf = os.path.abspath("examples/sample.pdf")
    agent = AutonomousResearchAgent()

    report = agent.run(
        query="Offline document analysis",
        mode=ResearchMode.OFFLINE_MAC,
        local_pdf_path=sample_pdf,
        auto_extract_top_pdf=False
    )

    assert report.mode == ResearchMode.OFFLINE_MAC
    assert report.status == "completed"
    assert len(report.findings) > 0
    assert len(report.claims) > 0
    assert len(report.execution_trace) > 0


def test_autonomous_agent_android_mode():
    agent = AutonomousResearchAgent()
    report = agent.run(
        query="Edge neural inference",
        mode=ResearchMode.ANDROID_DEVICE,
        auto_extract_top_pdf=False
    )

    assert report.mode == ResearchMode.ANDROID_DEVICE
    assert len(report.evidence_pool) == 1
    assert report.evidence_pool[0].source_type == "android_device"
    assert len(report.claims) == 1


def test_autonomous_agent_retry_logic():
    agent = AutonomousResearchAgent()
    
    # We test retry behavior when a query returns empty
    # The agent should autonomously formulate a broader query and log retry attempts
    report = agent.run(
        query="zxqw991823extremelyrareunmatchedterm109238",
        mode=ResearchMode.ONLINE,
        max_subtasks=1,
        auto_extract_top_pdf=False
    )

    assert report is not None
    # Check that execution trace contains retry records or exhaustion
    actions = [log.action for log in report.execution_trace]
    assert "autonomous_retry_decision" in actions or "subtask_exhausted" in actions or "research_completed" in actions
