import json
from pathlib import Path

from reportlab.pdfgen import canvas

from core.agent import AutonomousResearchAgent
from core.offline_analyzer import OfflinePDFAnalyzer
from core.planner import ResearchPlanner
from core.schemas import Claim, Evidence, ResearchMode, SubTask
from core.verification import ClaimVerifier
from core.report_generator import ReportGenerator
from research_tools.models import Paper, ToolResult


def test_offline_index_is_idempotent_and_no_match_returns_no_evidence(sample_pdf):
    analyzer = OfflinePDFAnalyzer()
    first = analyzer.index_pdf(str(sample_pdf))
    first_count = first["chunks_indexed"]

    second = analyzer.index_pdf(str(sample_pdf))

    assert first["success"] and second["success"]
    assert second["chunks_indexed"] == first_count
    assert len(analyzer.indexed_chunks) == first_count
    assert len(analyzer.search_offline("solar")) > 0
    assert analyzer.search_offline("quantum teleportation") == []


def test_offline_agent_uses_unique_evidence_and_isolates_runs(sample_pdf, tmp_path):
    agent = AutonomousResearchAgent()
    agent.llm._is_online = False
    first = agent.run(
        "solar panels",
        mode=ResearchMode.OFFLINE_MAC,
        local_pdf_path=str(sample_pdf),
        auto_extract_top_pdf=False,
    )
    assert first.evidence_pool
    assert len({e.id for e in first.evidence_pool}) == len(first.evidence_pool)
    assert "offline" in first.executive_summary.lower()
    assert "peer-reviewed repositories" not in first.executive_summary.lower()

    second_pdf = tmp_path / "different.pdf"
    pdf = canvas.Canvas(str(second_pdf), invariant=1)
    pdf.drawString(72, 740, "Quantum teleportation transfers quantum states.")
    pdf.showPage()
    pdf.save()

    second = agent.run(
        "quantum teleportation",
        mode=ResearchMode.OFFLINE_MAC,
        local_pdf_path=str(second_pdf),
        auto_extract_top_pdf=False,
    )
    assert second.evidence_pool
    assert all("different.pdf" in e.source_title for e in second.evidence_pool)
    assert all("solar panels" not in e.excerpt.lower() for e in second.evidence_pool)


def test_high_relevance_score_does_not_verify_unrelated_claim():
    claim = Claim(
        claim_id="c1",
        statement="Quantum teleportation cures diabetes in all patients.",
        evidence_ids=["e1"],
        confidence=0.95,
    )
    evidence = Evidence(
        id="e1",
        source_title="Ocean Climate Study",
        source_type="arxiv",
        citation="arXiv:2301.0001",
        excerpt="The study measures ocean temperatures and coral bleaching events.",
        relevance_score=0.99,
    )
    result = ClaimVerifier().verify_single_claim(claim, {"e1": evidence})
    assert result.verification_status == "insufficient"


def test_missing_evidence_reference_is_insufficient():
    claim = Claim(
        claim_id="c2",
        statement="A claim with a missing evidence reference.",
        evidence_ids=["missing"],
    )
    result = ClaimVerifier().verify_single_claim(claim, {})
    assert result.verification_status == "insufficient"


def test_hybrid_plan_includes_local_and_online_work():
    class FakeLLM:
        def generate(self, **kwargs):
            return json.dumps({
                "subtasks": [{
                    "task_id": "online_1",
                    "goal": "Find academic work",
                    "tool_name": "search_arxiv",
                    "query": "solar storage",
                }]
            })

    plan = ResearchPlanner(FakeLLM()).create_plan(
        "solar storage", mode=ResearchMode.HYBRID, local_pdf_path="paper.pdf"
    )
    tools = [task.tool_name for task in plan]
    assert "offline_pdf_index" in tools
    assert "offline_pdf_search" in tools
    assert "search_academic" in tools


def test_partial_provider_results_are_preserved():
    paper = Paper(
        paper_id="arxiv:2401.12345",
        title="A Solar Storage Study",
        authors=["Author"],
        published="2024",
        source="arxiv",
        url="https://arxiv.org/abs/2401.12345",
        abstract="Solar storage evidence passage.",
    )

    class PartialClient:
        def search(self, *args, **kwargs):
            return ToolResult("partial", papers=[paper], warnings=["Crossref unavailable"])

    agent = AutonomousResearchAgent(research_client=PartialClient())
    task = SubTask(
        task_id="t1",
        goal="search",
        tool_name="search_arxiv",
        query="solar storage",
        max_retries=0,
    )
    success, papers, retries = agent._execute_online_with_retry(task)
    assert success is True
    assert papers == [paper]
    assert retries == 0


def test_html_report_escapes_untrusted_research_content(tmp_path):
    from core.schemas import ResearchReport

    evidence = Evidence(
        id="ev1",
        source_title="<img src=x onerror=alert(1)>",
        source_type="arxiv",
        citation="arXiv:2301.0001",
        excerpt="<script>alert('evidence')</script> evidence excerpt.",
        url="javascript:alert(1)",
    )
    report = ResearchReport(
        query="<svg onload=alert(1)>",
        mode=ResearchMode.ONLINE,
        executive_summary="<script>alert('summary')</script>",
        findings=["<img src=x onerror=alert(1)>"],
        evidence_pool=[evidence],
        claims=[],
        execution_trace=[],
        total_sources_consulted=1,
        total_retries=0,
    )

    markdown = ReportGenerator.to_markdown(report)
    assert "<script>alert" not in markdown
    assert "&lt;script&gt;" in markdown

    html = ReportGenerator.to_html(report)
    assert "<script>alert" not in html
    assert "<svg onload" not in html
    assert "<img src=x" not in html
    assert "javascript:alert" not in html
    assert "&lt;script&gt;" in html

    pdf_path = tmp_path / "escaped.pdf"
    ReportGenerator.to_pdf(report, str(pdf_path))
    assert pdf_path.exists() and pdf_path.stat().st_size > 500



def test_local_model_synthesis_accepts_only_referenced_supported_claims(sample_pdf):
    class FakeLocalModel:
        _is_online = None

        def check_health(self):
            return {
                "online": True,
                "model_available": True,
                "active_model": "fake-local-model",
            }

        def generate(self, prompt, system=None, json_format=False):
            evidence_start = prompt.index("Evidence excerpts: ") + len("Evidence excerpts: ")
            evidence_end = prompt.index("\nCreate a concise evidence-grounded synthesis.")
            items = json.loads(prompt[evidence_start:evidence_end])
            first = items[0]
            return json.dumps({
                "executive_summary": "The local model summarized the supplied PDF passages.",
                "findings": [f"Evidence from {first['source_title']} was reviewed."],
                "claims": [{
                    "statement": first["excerpt"].split(".")[0] + ".",
                    "evidence_ids": [first["evidence_id"]],
                }],
            })

    agent = AutonomousResearchAgent(ollama_client=FakeLocalModel())
    report = agent.run(
        "solar panels",
        mode=ResearchMode.OFFLINE_MAC,
        local_pdf_path=str(sample_pdf),
        auto_extract_top_pdf=False,
    )
    assert "local model synthesis" in report.executive_summary.lower()
    assert report.claims
    assert report.claims[0].evidence_ids[0] in {ev.id for ev in report.evidence_pool}
    # The fake finding is unsupported by the PDF excerpt, so only the
    # separately verified claim text should be used as a fallback finding.
    assert report.findings == [report.claims[0].statement]



def test_same_paper_from_multiple_subtasks_is_added_once():
    shared = Paper(
        paper_id="arxiv:2401.10001v1",
        title="Privacy Preserving Distributed Battery Energy Storage Control",
        authors=["Researcher A"],
        published="2024",
        source="arxiv",
        url="https://arxiv.org/abs/2401.10001",
        abstract="Privacy preserving distributed battery energy storage control.",
    )
    first_only = Paper(
        paper_id="arxiv:2401.10002v1",
        title="Privacy Preserving Distributed Battery Energy Storage Coordination",
        authors=["Researcher B"],
        published="2024",
        source="arxiv",
        url="https://arxiv.org/abs/2401.10002",
        abstract="Privacy preserving distributed battery energy storage coordination.",
    )
    second_only = Paper(
        paper_id="arxiv:2401.10003v1",
        title="Privacy Preserving Distributed Battery Energy Storage Optimization",
        authors=["Researcher C"],
        published="2024",
        source="arxiv",
        url="https://arxiv.org/abs/2401.10003",
        abstract="Privacy preserving distributed battery energy storage optimization.",
    )

    class FakeLLM:
        _is_online = False

        def generate(self, **kwargs):
            return json.dumps({
                "subtasks": [
                    {
                        "task_id": "search_one",
                        "goal": "Search first topic aspect",
                        "tool_name": "search_arxiv",
                        "query": "privacy preserving distributed battery energy storage control",
                    },
                    {
                        "task_id": "search_two",
                        "goal": "Search second topic aspect",
                        "tool_name": "search_crossref",
                        "query": "privacy preserving distributed battery energy storage control",
                    },
                ]
            })

    class RepeatingClient:
        def __init__(self):
            self.calls = 0

        def search(self, *args, **kwargs):
            self.calls += 1
            papers = (
                [shared, first_only]
                if self.calls == 1
                else [shared, second_only]
            )
            return ToolResult("ok", papers=papers)

    client = RepeatingClient()
    agent = AutonomousResearchAgent(research_client=client, ollama_client=FakeLLM())
    report = agent.run(
        "privacy preserving distributed battery energy storage control",
        mode=ResearchMode.ONLINE,
        max_subtasks=2,
        auto_extract_top_pdf=False,
    )

    assert client.calls == 2
    assert len(report.evidence_pool) == 3
    assert len({item.id for item in report.evidence_pool}) == 3
    assert {item.source_title for item in report.evidence_pool} == {
        shared.title,
        first_only.title,
        second_only.title,
    }
    assert report.total_sources_consulted == 3
    duplicate_events = [
        step for step in report.execution_trace
        if step.action == "duplicate_papers_skipped"
    ]
    assert len(duplicate_events) == 1
    assert duplicate_events[0].details["count"] == 1


def test_online_agent_collects_and_counts_web_evidence():
    web_result = Paper(
        paper_id="web:school",
        title="Newton School of Technology",
        authors=[],
        published="2026-11-20",
        source="web",
        url="https://example.edu/about",
        abstract="Newton School of Technology offers software engineering and technology education.",
    )

    class FakeLLM:
        _is_online = False

        def generate(self, **kwargs):
            return json.dumps({"subtasks": []})

    class WebOnlyClient:
        def __init__(self):
            self.sources = []

        def search(self, query, *, sources, limit):
            self.sources.append(tuple(sources))
            return ToolResult("ok", papers=[web_result] if sources == ("web",) else [])

    client = WebOnlyClient()
    agent = AutonomousResearchAgent(research_client=client, ollama_client=FakeLLM())
    report = agent.run(
        "research about Newton School of Technology",
        mode=ResearchMode.ONLINE,
        max_subtasks=1,
        auto_extract_top_pdf=False,
    )

    assert client.sources == [("web",)]
    assert len(report.evidence_pool) == 1
    assert report.evidence_pool[0].source_type == "web"
    assert report.evidence_pool[0].url == web_result.url
    assert report.total_sources_consulted == 1
    assert report.claims
    assert report.claims[0].verification_status == "verified"
    assert any(step.action == "tool_success" for step in report.execution_trace)


def test_missing_tavily_key_is_reported_without_retry():
    from research_tools.models import ToolError

    class FakeLLM:
        _is_online = False

        def generate(self, **kwargs):
            return json.dumps({"subtasks": []})

    class UnconfiguredClient:
        def search(self, query, *, sources, limit):
            return ToolResult(
                "error",
                errors=[ToolError(
                    "missing_api_key",
                    "General web search is not configured.",
                    "web",
                )],
            )

    agent = AutonomousResearchAgent(
        research_client=UnconfiguredClient(),
        ollama_client=FakeLLM(),
    )
    report = agent.run(
        "research about Newton School of Technology",
        mode=ResearchMode.ONLINE,
        max_subtasks=1,
        auto_extract_top_pdf=False,
    )
    unavailable = [
        step for step in report.execution_trace
        if step.action == "provider_unavailable"
    ]
    assert len(unavailable) == 1
    assert unavailable[0].details["code"] == "missing_api_key"
    assert report.total_retries == 0
    assert report.evidence_pool == []


def test_same_title_web_and_academic_sources_keep_distinct_citations():
    web = Paper(
        "web:school",
        "Newton School of Technology",
        [],
        "2026",
        "web",
        "https://example.edu/about",
        abstract="Newton School of Technology provides software engineering education.",
    )
    academic = Paper(
        "arxiv:2401.10001",
        "Newton School of Technology",
        ["Researcher"],
        "2024",
        "arxiv",
        "https://arxiv.org/abs/2401.10001",
        abstract="Newton School of Technology is discussed in this academic work.",
    )

    class FakeLLM:
        _is_online = False

        def generate(self, **kwargs):
            return json.dumps({
                "subtasks": [{
                    "task_id": "academic",
                    "goal": "Search scholarly literature",
                    "tool_name": "search_arxiv",
                    "query": "newton school technology",
                }]
            })

    class MixedClient:
        def __init__(self):
            self.calls = []

        def search(self, query, *, sources, limit):
            self.calls.append(tuple(sources))
            return ToolResult("ok", papers=[web] if sources == ("web",) else [academic])

    client = MixedClient()
    agent = AutonomousResearchAgent(research_client=client, ollama_client=FakeLLM())
    report = agent.run(
        "research about Newton School of Technology",
        mode=ResearchMode.ONLINE,
        max_subtasks=2,
        auto_extract_top_pdf=False,
    )
    assert client.calls == [("web",), ("arxiv",)]
    assert len(report.evidence_pool) == 2
    assert {ev.source_type for ev in report.evidence_pool} == {"web", "arxiv"}
    assert report.total_sources_consulted == 2


def test_agent_deduplicates_same_paper_with_and_without_doi():
    from research_tools.models import Paper, ToolResult

    no_doi = Paper(
        "arxiv:1706.03762",
        "Attention Is All You Need",
        ["Ashish Vaswani"],
        "2017",
        "arxiv",
        "https://arxiv.org/abs/1706.03762",
        doi=None,
        abstract="Transformer architecture relies on self-attention mechanisms.",
    )
    with_doi = Paper(
        "doi:10.5555/3295222.3295349",
        "Attention Is All You Need",
        ["Ashish Vaswani"],
        "2017",
        "crossref",
        "https://doi.org/10.5555/3295222.3295349",
        doi="10.5555/3295222.3295349",
        abstract="Transformer architecture relies on self-attention mechanisms.",
    )

    class FakeLLM:
        _is_online = False

        def generate(self, **kwargs):
            return json.dumps({
                "subtasks": [
                    {"task_id": "t1", "goal": "arXiv", "tool_name": "search_arxiv", "query": "attention is all you need"},
                    {"task_id": "t2", "goal": "Crossref", "tool_name": "search_crossref", "query": "attention is all you need"},
                ]
            })

    class DupClient:
        def search(self, query, *, sources, limit):
            if sources == ("arxiv",):
                return ToolResult("ok", papers=[no_doi])
            return ToolResult("ok", papers=[with_doi])

    agent = AutonomousResearchAgent(research_client=DupClient(), ollama_client=FakeLLM())
    report = agent.run(
        "attention is all you need",
        mode=ResearchMode.ONLINE,
        max_subtasks=3,
        auto_extract_top_pdf=False,
    )
    assert len(report.evidence_pool) == 1
    assert any(step.action == "duplicate_papers_skipped" for step in report.execution_trace)


def test_agent_does_not_retry_local_searxng_connection_refused():
    from research_tools.models import Paper, ToolError, ToolResult

    academic = Paper(
        "doi:10.1234/attn",
        "Attention Is All You Need",
        ["Author"],
        "2024",
        "crossref",
        "https://doi.org/10.1234/attn",
        doi="10.1234/attn",
        abstract="Attention mechanisms improve sequence modeling.",
    )

    class FakeLLM:
        _is_online = False

        def generate(self, **kwargs):
            return json.dumps({
                "subtasks": [
                    {"task_id": "t1", "goal": "Crossref", "tool_name": "search_crossref", "query": "attention is all you need"},
                ]
            })

    class OfflineSearXNGClient:
        def __init__(self):
            self.web_calls = 0

        def search(self, query, *, sources, limit):
            if sources == ("web",):
                self.web_calls += 1
                return ToolResult("error", errors=[ToolError("network_error", "Connection refused", "searxng", True)])
            return ToolResult("ok", papers=[academic])

    client = OfflineSearXNGClient()
    agent = AutonomousResearchAgent(research_client=client, ollama_client=FakeLLM())
    report = agent.run(
        "attention is all you need",
        mode=ResearchMode.ONLINE,
        max_subtasks=2,
        auto_extract_top_pdf=False,
    )
    assert client.web_calls == 1
    assert report.total_retries == 0
    assert any(step.action == "provider_unavailable" for step in report.execution_trace)
