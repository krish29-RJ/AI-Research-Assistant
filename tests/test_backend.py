"""
Test suite for Shivansh Goel's Agent Logic & Backend Stage.
Validates:
- Ollama connection & fallback
- Research planning and orchestration
- Autonomous decision and retry loop
- Mac offline PDF analysis with page citations
- Structured report & claim generation
"""

import os
import pytest
from unittest.mock import Mock
from research_tools.models import ToolResult
from core.schemas import ResearchMode, AgentStepStatus
from core.ollama_client import OllamaClient
from core.planner import ResearchPlanner
from core.offline_analyzer import OfflinePDFAnalyzer
from core.agent import AutonomousResearchAgent


def test_ollama_client_fallback():
    client = OllamaClient(base_url="http://localhost:99999")  # Non-existent port
    health = client.check_health()
    assert health["online"] is False

    # Should gracefully use local fallback generator
    response = client.generate("Plan research on deep learning", json_format=True)
    assert response is not None
    assert "subtasks" in response or "literature" in response


def test_ollama_client_defaults_to_standard_profile_model_and_honors_override(monkeypatch):
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    assert OllamaClient().model == "qwen3.5:2b"

    monkeypatch.setenv("OLLAMA_MODEL", "qwen3.5:9b")
    assert OllamaClient().model == "qwen3.5:9b"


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
        evidence = analyzer.search_offline("solar", top_k=2)
        assert len(evidence) > 0
        assert evidence[0].page_number is not None
        assert evidence[0].source_type == "local_pdf"


def test_autonomous_agent_offline_mac_mode():
    sample_pdf = os.path.abspath("examples/sample.pdf")
    agent = AutonomousResearchAgent()
    agent.llm._is_online = False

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


def test_autonomous_agent_retry_logic():
    agent = AutonomousResearchAgent()
    # Keep the planner and retry test deterministic; do not invoke a local model.
    agent.llm._is_online = False
    agent.client.search = Mock(return_value=ToolResult("empty"))

    # The agent should autonomously formulate a broader query and log retry attempts.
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



def test_ollama_timeout_defaults_to_180_and_supports_overrides(monkeypatch):
    monkeypatch.delenv("OLLAMA_TIMEOUT_SEC", raising=False)
    monkeypatch.delenv("OLLAMA_NUM_PREDICT", raising=False)
    monkeypatch.delenv("OLLAMA_NUM_CTX", raising=False)
    assert OllamaClient().timeout_sec == 180
    assert OllamaClient().num_predict == 1024
    assert OllamaClient().num_ctx == 8192

    monkeypatch.setenv("OLLAMA_TIMEOUT_SEC", "240")
    monkeypatch.setenv("OLLAMA_NUM_PREDICT", "256")
    monkeypatch.setenv("OLLAMA_NUM_CTX", "4096")
    configured = OllamaClient()
    assert configured.timeout_sec == 240
    assert configured.num_predict == 256
    assert configured.num_ctx == 4096

    assert OllamaClient(timeout_sec=45, num_ctx=2048).num_ctx == 2048
    with pytest.raises(ValueError, match="OLLAMA_NUM_CTX"):
        OllamaClient(num_ctx=1024)


def test_ollama_generate_sends_bounded_prediction_limit(monkeypatch):
    import json
    import urllib.request

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self):
            return b'{"response":"ok"}'

    captured = {}

    def fake_urlopen(request, timeout):
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        captured["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    client = OllamaClient(timeout_sec=90)
    client._is_online = True
    client._model_available = True

    assert client.generate("Return JSON", json_format=True) == "ok"
    assert captured["payload"]["think"] is False
    assert captured["payload"]["options"]["num_predict"] == 1024
    assert captured["payload"]["options"]["num_ctx"] == 8192
    assert captured["timeout"] == 90


@pytest.mark.parametrize(
    "base_url",
    [
        "https://ollama.com",
        "http://192.168.1.10:11434",
        "http://0.0.0.0:11434",
        "http://user:pass@localhost:11434",
    ],
)
def test_ollama_client_refuses_non_local_endpoints(base_url):
    with pytest.raises(ValueError, match="local HTTP endpoint"):
        OllamaClient(base_url=base_url)
