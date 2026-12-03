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


def test_executive_summary_does_not_echo_long_prompt_and_summarizes_evidence():
    agent = AutonomousResearchAgent()
    query = (
        "Conduct a comprehensive analysis of n8n. Explain workflows, triggers, nodes, "
        "Docker installation, integrations, error handling, security and real-world use "
        "cases. Compare relevant approaches and identify limitations."
    )
    evidence = [
        Evidence(
            id="local_1",
            source_title="n8n-lecture.pdf",
            source_type="local_pdf",
            citation="n8n-lecture.pdf, Page 3",
            excerpt=(
                "n8n connects apps and automates tasks using workflows. "
                "A workflow is a series of steps that runs automatically."
            ),
            page_number=3,
        ),
        Evidence(
            id="local_2",
            source_title="n8n-lecture.pdf",
            source_type="local_pdf",
            citation="n8n-lecture.pdf, Page 13",
            excerpt=(
                "Do not expose n8n to the internet as-is. Keep port 5678 on localhost "
                "unless protection is configured."
            ),
            page_number=13,
        ),
    ]

    agent._model_summary = None
    summary = agent._generate_executive_summary(
        query=query,
        mode=ResearchMode.OFFLINE_MAC,
        findings=[],
        evidence_pool=evidence,
    )

    assert query not in summary
    assert "Offline analysis of the uploaded PDF" in summary
    assert "n8n connects apps and automates tasks" in summary
    assert "Keep port 5678 on localhost" in summary
    assert "extractive summary" in summary

    agent._model_summary = None
    agent.execution_trace = [type("Step", (), {"action": "local_model_synthesis"})()]
    verified_summary = agent._generate_executive_summary(
        query=query,
        mode=ResearchMode.OFFLINE_MAC,
        findings=[
            "n8n connects apps and automates tasks using workflows. [local_1]",
            "Keep port 5678 on localhost unless protection is configured. [local_2]",
        ],
        evidence_pool=evidence,
    )
    assert query not in verified_summary
    assert verified_summary.startswith("The evidence identifies these principal finding(s)")
    assert "n8n connects apps and automates tasks using workflows" in verified_summary
    assert "Keep port 5678 on localhost" in verified_summary
    assert "Only 2 finding(s) passed the text-and-citation checks" in verified_summary

    agent._model_summary = (
        "The supplied document describes n8n as a workflow automation platform "
        "that connects applications through trigger-led sequences. It also emphasizes "
        "local deployment, persistent storage, and protecting credentials and network access."
    )
    model_summary = agent._generate_executive_summary(
        query=query,
        mode=ResearchMode.OFFLINE_MAC,
        findings=[],
        evidence_pool=evidence,
    )
    assert model_summary.startswith("The supplied document describes n8n")
    assert query not in model_summary
    assert "Evidence basis: 2 substantive passage(s)" in model_summary


def test_short_executive_summary_expands_with_complete_evidence_and_scope():
    agent = AutonomousResearchAgent()
    evidence = [
        Evidence(
            id="web_ai_1",
            source_title="AI and Information Systems",
            source_type="web",
            citation="Web source: https://example.org/ai-systems",
            excerpt=(
                "Artificial intelligence tools can aid significantly in information "
                "system development. However, there has yet to be a comprehensive "
                "study on how ..."
            ),
            url="https://example.org/ai-systems",
            relevance_score=0.8,
        ),
        Evidence(
            id="web_ai_2",
            source_title="AI in Software Engineering",
            source_type="web",
            citation="Web source: https://example.org/ai-software",
            excerpt=(
                "Deeply integrated into contemporary software development, AI allows "
                "systems to dynamically adapt to conditions rather than rely exclusively "
                "on ..."
            ),
            url="https://example.org/ai-software",
            relevance_score=0.7,
        ),
    ]

    summary = agent._expand_executive_summary(
        "The available sources describe the growing role of AI in software development.",
        evidence,
    )

    assert 65 <= len(summary.split()) <= 120
    assert "Artificial intelligence tools can aid significantly" in summary
    assert "bounded account of the retrieved material" in summary
    assert "comprehensive study on how ..." not in summary


def test_executive_summary_excludes_title_author_metadata_but_keeps_research_sentences():
    agent = AutonomousResearchAgent()
    evidence = Evidence(
        id="local_battery_metadata",
        source_title="battery-energy-storage.pdf",
        source_type="local_pdf",
        citation="battery-energy-storage.pdf, Page 1",
        excerpt=(
            "Privacy-Preserving Distributed Control for a Networked Battery Energy "
            "Storage System Mihitha Rao, Department of Electrical Engineering, "
            "Example University. The proposed controller balances state of charge "
            "across networked battery units while keeping private measurements "
            "within each unit. "
            "Privacy-Preserving Distributed Control for a Networked Battery Energy "
            "Storage System coordinates state-of-charge balancing across distributed "
            "battery units."
        ),
        page_number=1,
    )

    summary = agent._expand_executive_summary(
        "The report examines privacy-preserving control in networked battery systems.",
        [evidence],
    )

    assert "Mihitha Rao" not in summary
    assert "Department of Electrical Engineering" not in summary
    assert "Example University" not in summary
    assert "The proposed controller balances state of charge" in summary

    # The uploaded PDF's filename may not match its embedded paper title, and
    # its extracted author line may contain names without affiliation labels.
    filename_only_source = Evidence(
        id="local_author_line",
        source_title="real_bess_research.pdf",
        source_type="local_pdf",
        citation="real_bess_research.pdf, Page 1",
        excerpt=(
            "Privacy-Preserving Distributed Control for a Networked Battery Energy "
            "Storage System Mihitha Rao and Rohan Kumar."
        ),
        page_number=1,
    )
    filename_summary = agent._expand_executive_summary(
        "The report examines privacy-preserving control in networked battery systems.",
        [filename_only_source],
    )
    assert "Mihitha Rao" not in filename_summary
    assert "Rohan Kumar" not in filename_summary

    # A genuine proposition beginning with a paper title must remain eligible.
    title_led_evidence = Evidence(
        id="local_title_led_claim",
        source_title="battery-energy-storage.pdf",
        source_type="local_pdf",
        citation="battery-energy-storage.pdf, Page 2",
        excerpt=(
            "Privacy-Preserving Distributed Control for a Networked Battery Energy "
            "Storage System coordinates state-of-charge balancing across distributed "
            "battery units."
        ),
        page_number=2,
    )
    title_led_summary = agent._expand_executive_summary(
        "An independent analysis considers distributed energy coordination.",
        [title_led_evidence],
    )
    assert "coordinates state-of-charge balancing" in title_led_summary


def test_hybrid_summary_distinguishes_rejected_results_from_metadata_only_results():
    local_evidence = Evidence(
        id="local_battery",
        source_title="battery-storage.pdf",
        source_type="local_pdf",
        citation="battery-storage.pdf, Page 4",
        excerpt=(
            "Distributed battery energy storage systems can coordinate power "
            "balancing while preserving operational constraints across units."
        ),
        page_number=4,
    )
    metadata_only_evidence = Evidence(
        id="crossref_metadata",
        source_title="Privacy Preserving Battery Storage Coordination",
        source_type="crossref",
        citation="DOI: 10.0000/example",
        excerpt="Privacy Preserving Battery Storage Coordination",
    )

    def make_agent(filter_details=None):
        agent = AutonomousResearchAgent()
        if filter_details is not None:
            agent.execution_trace = [
                type("Step", (), {
                    "action": "search_results_filtered",
                    "details": filter_details,
                })()
            ]
        return agent

    rejected_summary = make_agent({
        "source_type": "all", "retrieved": 3, "accepted": 0, "rejected": 3,
    })._generate_executive_summary(
        "battery storage", ResearchMode.HYBRID, [], [local_evidence]
    )
    assert "returned 3 record(s), but none passed the relevance filter" in rejected_summary
    assert "available excerpts did not contain substantive research text" not in rejected_summary

    metadata_summary = make_agent({
        "source_type": "all", "retrieved": 3, "accepted": 1, "rejected": 2,
    })._generate_executive_summary(
        "battery storage",
        ResearchMode.HYBRID,
        [],
        [local_evidence, metadata_only_evidence],
    )
    assert "accepted 1 record(s)" in metadata_summary
    assert "did not contain substantive research text" in metadata_summary
    assert "none passed the relevance filter" not in metadata_summary

    no_results_summary = make_agent()._generate_executive_summary(
        "battery storage", ResearchMode.HYBRID, [], [local_evidence]
    )
    assert "No substantive online academic passages were returned" in no_results_summary
    assert "relevance filter" not in no_results_summary


def test_model_summary_and_verified_extractive_claim_survive_empty_model_claims():
    class FakeLocalModel:
        _is_online = None

        def check_health(self):
            return {
                "online": True,
                "model_available": True,
                "active_model": "fake-local-model",
            }

        def generate(self, prompt, system=None, json_format=False):
            return json.dumps({
                "executive_summary": (
                    "n8n connects apps and automates tasks using workflows. "
                    "The platform guarantees perfect security."
                ),
                "findings": [{
                    "statement": "n8n connects apps and automates tasks using workflows.",
                    "evidence_ids": ["local_n8n"],
                }],
                "claims": [],
            })

    evidence = Evidence(
        id="local_n8n",
        source_title="n8n.pdf",
        source_type="local_pdf",
        citation="n8n.pdf, Page 3",
        excerpt="n8n connects apps and automates tasks using workflows.",
        page_number=3,
    )
    agent = AutonomousResearchAgent(ollama_client=FakeLocalModel())
    agent.research_topic = "n8n workflows"
    agent._active_mode = ResearchMode.OFFLINE_MAC

    result = agent._synthesize_with_local_model("Explain n8n", [evidence])

    assert result is not None
    findings, claims = result
    assert len(findings) == 1
    assert len(claims) == 1
    assert claims[0].statement == "n8n connects apps and automates tasks using workflows."
    assert claims[0].evidence_ids == ["local_n8n"]
    assert claims[0].verification_status == "verified"
    assert agent._model_summary == (
        "n8n connects apps and automates tasks using workflows."
    )
    assert "guarantees perfect security" not in agent._model_summary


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
            self.last_prompt = prompt
            self.last_system = system
            evidence_start = prompt.index("Evidence excerpts: ") + len("Evidence excerpts: ")
            evidence_end = prompt.index("\nCreate a concise evidence-grounded synthesis.")
            items = json.loads(prompt[evidence_start:evidence_end])
            first = items[0]
            return json.dumps({
                "executive_summary": (
                    "The supplied PDF states that "
                    + first["excerpt"].split(".")[0]
                    + "."
                ),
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
    assert report.executive_summary.startswith("The supplied PDF states that")
    assert "local model synthesis for" not in report.executive_summary.lower()
    assert "Evidence basis:" in report.executive_summary
    assert "standalone" in agent.llm.last_system.lower()
    assert "not a conversational reply" in agent.llm.last_system.lower()
    assert "finished research report" in agent.llm.last_prompt.lower()
    assert "selected excerpts" in agent.llm.last_prompt.lower()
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


def test_agent_deduplicates_same_publication_and_enriches_missing_doi():
    from research_tools.models import Paper, ToolError, ToolResult

    arxiv_paper = Paper(
        "arxiv:1706.03762", "Attention Is All You Need", ["Ashish Vaswani"], "2017",
        "arxiv", "https://arxiv.org/abs/1706.03762",
        abstract="Transformer architecture relies on self attention mechanisms.",
    )
    crossref_paper = Paper(
        "doi:10.5555/3295222.3295349", "Attention Is All You Need", ["Ashish Vaswani"], "2017",
        "crossref", "https://doi.org/10.5555/3295222.3295349",
        doi="10.5555/3295222.3295349",
        abstract="Transformer architecture relies on self attention mechanisms.",
    )

    class FakeLLM:
        _is_online = False

        def generate(self, **kwargs):
            return json.dumps({"subtasks": [
                {"task_id": "t1", "goal": "arXiv", "tool_name": "search_arxiv", "query": "attention is all you need"},
                {"task_id": "t2", "goal": "Crossref", "tool_name": "search_crossref", "query": "attention is all you need"},
            ]})

    class FakeClient:
        def __init__(self):
            self.calls = []

        def search(self, query, *, sources, limit):
            self.calls.append((query, sources))
            if sources == ("web",):
                return ToolResult("error", errors=[
                    ToolError("network_error", "Local SearXNG is stopped", "searxng", True)
                ])
            if sources == ("arxiv",):
                return ToolResult("ok", papers=[arxiv_paper])
            if sources == ("crossref",):
                return ToolResult("ok", papers=[crossref_paper])
            return ToolResult("empty")

    research_client = FakeClient()
    agent = AutonomousResearchAgent(research_client=research_client, ollama_client=FakeLLM())
    report = agent.run(
        "attention is all you need", mode=ResearchMode.ONLINE,
        max_subtasks=3, auto_extract_top_pdf=False,
    )
    assert len(report.evidence_pool) == 1
    assert report.evidence_pool[0].doi == "10.5555/3295222.3295349"
    assert any(step.action == "duplicate_papers_skipped" for step in report.execution_trace)


def test_agent_does_not_retry_local_searxng_connection_refused():
    from research_tools.models import ToolError, ToolResult

    class OfflineSearXNGClient:
        def __init__(self):
            self.web_calls = 0

        def search(self, query, *, sources, limit):
            if sources == ("web",):
                self.web_calls += 1
                return ToolResult("error", errors=[
                    ToolError("network_error", "Connection refused", "searxng", True)
                ])
            return ToolResult("empty")

    client = OfflineSearXNGClient()
    agent = AutonomousResearchAgent(research_client=client)
    agent.research_topic = "renewable energy storage"
    task = SubTask(
        task_id="web-offline", goal="General web search", tool_name="search_web",
        query="renewable energy storage", max_retries=2,
    )
    success, papers, retries = agent._execute_online_with_retry(task)
    assert success is False
    assert papers == []
    assert retries == 0
    assert client.web_calls == 1
    assert any(step.action == "provider_unavailable" for step in agent.execution_trace)


def test_agent_tries_next_pdf_when_first_has_no_relevant_passages():
    from research_tools.models import Chunk, Document, Paper, ToolResult

    first = Paper(
        "paper:first", "Cooking Guide", [], "2024", "crossref",
        "https://example.org/first", pdf_url="https://example.org/first.pdf",
    )
    second = Paper(
        "paper:second", "Renewable Energy Storage", [], "2025", "crossref",
        "https://example.org/second", pdf_url="https://example.org/second.pdf",
    )
    irrelevant_text = "This recipe combines flour, sugar, eggs, butter, and vanilla extract."
    relevant_text = (
        "Renewable energy storage systems use battery storage to balance variable solar power "
        "and improve electricity availability during periods of low generation."
    )
    first_doc = Document(
        "paper:first", "first.pdf", "a" * 64, 1, [],
        [Chunk("first-chunk", "paper:first", 1, "1", 0, len(irrelevant_text), irrelevant_text)],
    )
    second_doc = Document(
        "paper:second", "second.pdf", "b" * 64, 1, [],
        [Chunk("second-chunk", "paper:second", 1, "1", 0, len(relevant_text), relevant_text)],
    )

    class FakeClient:
        def __init__(self):
            self.calls = []

        def fetch_and_extract(self, paper, **kwargs):
            self.calls.append(paper.paper_id)
            document = first_doc if paper.paper_id == "paper:first" else second_doc
            return ToolResult("ok", document=document)

    client = FakeClient()
    agent = AutonomousResearchAgent(research_client=client)
    agent.research_topic = "renewable energy storage"
    agent._paper_relevance_scores = {"paper:first": 0.9, "paper:second": 0.8}
    evidence = []
    agent._extract_deep_pdf_evidence([first, second], evidence)

    assert client.calls == ["paper:first", "paper:second"]
    assert len(evidence) == 1
    assert evidence[0].url == "https://example.org/second.pdf"
    assert evidence[0].id == "deep_ev_second-chunk"


def test_hybrid_local_pdf_translation_never_uses_external_service(monkeypatch):
    from core.schemas import Evidence

    class OfflineLLM:
        _is_online = False

    def forbidden_http(*args, **kwargs):
        raise AssertionError("Private uploaded PDF text must not be sent to external translation")

    monkeypatch.setattr("core.translator.requests.get", forbidden_http)
    agent = AutonomousResearchAgent(ollama_client=OfflineLLM())
    agent._active_mode = ResearchMode.HYBRID
    evidence = Evidence(
        id="local_1", source_title="uploaded.pdf", source_type="local_pdf",
        citation="uploaded.pdf, Page 1",
        excerpt="Penelitian ini bertujuan untuk mengetahui pengaruh energi surya terhadap penyimpanan baterai.",
    )
    agent.offline_analyzer.indexed_chunks = [object()]
    agent.offline_analyzer.search_offline = lambda _query: [evidence]
    task = SubTask(
        task_id="local-search", goal="Search uploaded PDF", tool_name="offline_pdf_search",
        query="solar energy", max_retries=0,
    )
    result = agent._execute_offline_subtask(task, "uploaded.pdf")
    assert result[0].excerpt.startswith("Penelitian ini")
    assert result[0].source_title == "uploaded.pdf"


def test_agent_skips_arxiv_after_temporary_failure_but_continues_crossref():
    from unittest.mock import Mock
    from research_tools.models import ToolError, ToolResult

    class TemporaryArxivFailureClient:
        def __init__(self):
            self.calls = []

        def search(self, query, *, sources, limit):
            self.calls.append((query, sources))
            if "arxiv" in sources:
                return ToolResult("error", errors=[
                    ToolError("rate_limited", "arXiv temporarily refused the request", "arxiv", True)
                ])
            return ToolResult("empty")

    client = TemporaryArxivFailureClient()
    agent = AutonomousResearchAgent(research_client=client)
    agent.research_topic = "renewable energy storage"
    agent.planner.reformulate_query = Mock(return_value="broader renewable energy storage")
    task = SubTask(
        task_id="academic-search", goal="Search scholarly providers",
        tool_name="search_academic", query="renewable energy storage", max_retries=1,
    )

    success, papers, retries = agent._execute_online_with_retry(task)

    assert success is False
    assert papers == []
    # The agent's existing counter includes the terminal exhausted attempt.
    assert retries == 2
    assert client.calls == [
        ("renewable energy storage", ("arxiv", "crossref")),
        ("renewable energy storage", ("crossref",)),
        ("broader renewable energy storage", ("crossref",)),
    ]
    assert sum(step.action == "provider_temporarily_unavailable" for step in agent.execution_trace) == 1
