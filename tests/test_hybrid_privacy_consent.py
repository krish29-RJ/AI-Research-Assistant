import pytest
from fastapi.testclient import TestClient

from api.server import app
from core.agent import AutonomousResearchAgent
from core.schemas import ResearchMode, ResearchReport


def _report(query="Hybrid consent test"):
    return ResearchReport(
        query=query,
        mode=ResearchMode.HYBRID,
        executive_summary="Consent-gated test report",
        findings=[],
        evidence_pool=[],
        claims=[],
        execution_trace=[],
        total_sources_consulted=0,
        total_retries=0,
    )


def test_agent_rejects_hybrid_before_planning_without_explicit_approval(tmp_path):
    class FakeClient:
        calls = 0

        def search(self, *_args, **_kwargs):
            self.calls += 1
            raise AssertionError("No provider query may run without approval.")

    class FakeLLM:
        def generate(self, **_kwargs):
            raise AssertionError("The planner must not run without approval.")

    research_client = FakeClient()
    agent = AutonomousResearchAgent(
        research_client=research_client,
        ollama_client=FakeLLM(),
        download_dir=tmp_path,
    )

    with pytest.raises(ValueError, match="explicit approval"):
        agent.run(
            "compare this paper",
            mode=ResearchMode.HYBRID,
            local_pdf_path="examples/sample.pdf",
        )

    assert research_client.calls == 0
    assert agent.execution_trace == []


def test_agent_reaches_planner_only_after_hybrid_approval(tmp_path):
    class ApprovalReached(Exception):
        pass

    class FakeLLM:
        def generate(self, **_kwargs):
            return "{}"

    agent = AutonomousResearchAgent(ollama_client=FakeLLM(), download_dir=tmp_path)

    def verify_approval(*_args, **_kwargs):
        raise ApprovalReached

    agent.planner.create_plan = verify_approval

    with pytest.raises(ApprovalReached):
        agent.run(
            "compare this paper",
            mode=ResearchMode.HYBRID,
            local_pdf_path="examples/sample.pdf",
            hybrid_external_search_approved=True,
        )


def test_api_rejects_hybrid_without_approval_before_calling_agent(tmp_path, monkeypatch):
    from api import server

    def unexpected_run(**_kwargs):
        raise AssertionError("Agent must not be called without Hybrid approval.")

    monkeypatch.setattr(server.agent, "run", unexpected_run)
    response = TestClient(app).post(
        "/api/research/run",
        json={
            "query": "compare this paper",
            "mode": "hybrid",
            "local_pdf_path": "examples/sample.pdf",
        },
    )

    assert response.status_code == 400
    assert "explicit approval" in response.json()["detail"]


def test_api_passes_explicit_hybrid_approval_to_agent(tmp_path, monkeypatch):
    from api import server
    from core.research_history import ResearchHistoryStore

    captured = {}
    monkeypatch.setattr(server, "history_store", ResearchHistoryStore(tmp_path / "history.sqlite3"))

    def fake_run(**kwargs):
        captured.update(kwargs)
        return _report(kwargs["query"])

    monkeypatch.setattr(server.agent, "run", fake_run)
    response = TestClient(app).post(
        "/api/research/run",
        json={
            "query": "compare this paper",
            "mode": "hybrid",
            "local_pdf_path": "examples/sample.pdf",
            "hybrid_external_search_approved": True,
        },
    )

    assert response.status_code == 200
    assert captured["hybrid_external_search_approved"] is True
    assert captured["mode"] == ResearchMode.HYBRID
