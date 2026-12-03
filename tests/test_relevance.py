import json

from reportlab.pdfgen import canvas

from core.agent import AutonomousResearchAgent
from core.planner import ResearchPlanner
from core.relevance import (
    extract_document_topic,
    normalize_search_query,
    paper_relevance_score,
    rank_relevant_papers,
    rank_relevant_web_results,
)
from core.schemas import Claim, Evidence, ResearchMode, ResearchReport, SubTask
from core.verification import ClaimVerifier
from research_tools.models import Paper, ToolResult


def _paper(paper_id, title, abstract):
    return Paper(
        paper_id=paper_id,
        title=title,
        authors=["Researcher"],
        published="2024",
        source="arxiv",
        url=f"https://arxiv.org/abs/{paper_id}",
        abstract=abstract,
    )


def test_online_entity_query_removes_instruction_words_but_keeps_entity_terms():
    assert normalize_search_query("research about newton school of technology") == "newton school technology"


def test_newton_school_query_rejects_keyword_collision_results():
    query = normalize_search_query("research about newton school of technology")
    results = [
        _paper("arxiv:2603.01172v1", "Midterm Status Report of the ILC Technology Network Activities",
               "The ILC Technology Network was established to advance engineering studies."),
        _paper("arxiv:1603.03380v1", "The Dynamics of the Schrodinger-Newton System",
               "We probe the dynamics of a modified form of the Schrodinger-Newton system."),
        _paper("arxiv:2106.09310v1", "Trends and Characteristics of High-Frequency Type II Bursts",
               "Solar radio bursts serve as early indicators of space weather events."),
        _paper("doi:10.1086/437098", "Some Elementary Facts about the English Elementary School A W Newton",
               "Some elementary facts about the English elementary school."),
        _paper("doi:10.32764/newton.v6i1.6165", "School Inventory Management Using Android Based QR code",
               "Inventory management of school facilities improves asset management."),
    ]
    accepted, rejected = rank_relevant_papers(results, query)
    assert accepted == []
    assert len(rejected) == len(results)


def test_topic_relevance_accepts_matching_workflow_automation_research():
    relevant = _paper(
        "arxiv:2401.12345",
        "Workflow Automation for Business Process Integration",
        "This paper studies workflow automation systems, task orchestration and integration.",
    )
    unrelated = _paper(
        "arxiv:2401.99999",
        "A Study of Quantum Materials",
        "We investigate electronic properties in layered quantum materials.",
    )
    accepted, rejected = rank_relevant_papers([unrelated, relevant], "workflow automation")
    assert [paper.paper_id for paper, _ in accepted] == ["arxiv:2401.12345"]
    assert [paper.paper_id for paper, _ in rejected] == ["arxiv:2401.99999"]
    assert paper_relevance_score(relevant, "workflow automation") >= 0.70


def test_hybrid_plan_uses_document_topic_and_both_academic_providers(tmp_path):
    pdf_path = tmp_path / "workflow.pdf"
    pdf = canvas.Canvas(str(pdf_path), invariant=1)
    pdf.drawString(72, 740, "n8n: Automate Anything Visually")
    pdf.drawString(72, 710, "Workflow automation connects applications and triggers actions.")
    pdf.showPage()
    pdf.save()

    class FakeLLM:
        def generate(self, **kwargs):
            return json.dumps({"subtasks": []})

    plan = ResearchPlanner(FakeLLM()).create_plan(
        "Compare methods, benefits and limitations of the uploaded paper",
        mode=ResearchMode.HYBRID,
        local_pdf_path=str(pdf_path),
    )
    by_tool = {task.tool_name: task for task in plan}
    assert by_tool["offline_pdf_search"].query == "workflow automation"
    assert by_tool["search_academic"].query == "workflow automation"
    assert len(plan) == 3


def test_hybrid_plan_uses_specific_user_research_topic(tmp_path):
    pdf_path = tmp_path / "solar.pdf"
    pdf = canvas.Canvas(str(pdf_path), invariant=1)
    pdf.drawString(72, 740, "Solar energy")
    pdf.drawString(72, 710, "Solar panels convert sunlight into electricity.")
    pdf.showPage()
    pdf.save()

    class FakeLLM:
        def generate(self, **kwargs):
            return json.dumps({"subtasks": []})

    plan = ResearchPlanner(FakeLLM()).create_plan(
        "solar energy",
        mode=ResearchMode.HYBRID,
        local_pdf_path=str(pdf_path),
    )
    by_tool = {task.tool_name: task for task in plan}
    assert by_tool["offline_pdf_search"].query == "solar energy"
    assert by_tool["search_academic"].query == "solar energy"


def test_document_topic_uses_short_heading_without_absorbing_body_sentence(tmp_path):
    pdf_path = tmp_path / "solar.pdf"
    pdf = canvas.Canvas(str(pdf_path), invariant=1)
    pdf.drawString(72, 740, "Solar energy")
    pdf.drawString(72, 710, "Solar panels convert sunlight into electricity.")
    pdf.showPage()
    pdf.save()

    assert extract_document_topic(pdf_path) == "solar energy"


def test_document_topic_comes_from_pdf_not_comparison_instruction(tmp_path):
    pdf_path = tmp_path / "n8n.pdf"
    pdf = canvas.Canvas(str(pdf_path), invariant=1)
    pdf.drawString(72, 740, "n8n Automate Anything Visually")
    pdf.drawString(72, 710, "Workflow automation and node triggers connect apps.")
    pdf.showPage()
    pdf.save()

    assert extract_document_topic(pdf_path, "compare this paper") == "workflow automation"


def test_document_topic_prefers_academic_title_over_repeated_body_words(tmp_path):
    pdf_path = tmp_path / "battery-storage-paper.pdf"
    pdf = canvas.Canvas(str(pdf_path), invariant=1)
    pdf.drawString(72, 760, "Privacy-Preserving Distributed Control for a")
    pdf.drawString(72, 738, "Networked Battery Energy Storage System")
    pdf.drawString(72, 715, "Mihitha Maithripala, Zongli Lin")
    pdf.drawString(72, 695, "Abstract")
    pdf.drawString(
        72, 675,
        "Distributed battery energy storage systems require privacy-preserving control."
    )
    pdf.drawString(
        72, 655,
        "Power unit that power unit that power unit that power unit that."
    )
    pdf.drawString(72, 635, "Keywords: battery energy storage, distributed control")
    pdf.drawString(72, 615, "1. Introduction")
    pdf.drawString(
        72, 595,
        "Power unit that power unit that power unit that power unit that."
    )
    pdf.showPage()
    pdf.save()

    assert extract_document_topic(pdf_path) == (
        "privacy-preserving distributed control networked battery energy storage system"
    )


def test_agent_does_not_add_irrelevant_provider_results_to_evidence():
    irrelevant = _paper(
        "arxiv:1603.03380v1",
        "The Dynamics of the Schrodinger-Newton System",
        "We probe the dynamics of a modified form of the Schrodinger-Newton system.",
    )

    class FakeLLM:
        def generate(self, **kwargs):
            return json.dumps({
                "subtasks": [{
                    "task_id": "one",
                    "goal": "Search academic work",
                    "tool_name": "search_arxiv",
                    "query": "newton school technology",
                }]
            })

    class FakeClient:
        def search(self, *args, **kwargs):
            return ToolResult("ok", papers=[irrelevant])

    agent = AutonomousResearchAgent(research_client=FakeClient(), ollama_client=FakeLLM())
    agent.llm._is_online = False
    report = agent.run(
        "research about newton school of technology",
        mode=ResearchMode.ONLINE,
        max_subtasks=1,
        auto_extract_top_pdf=False,
    )
    assert report.evidence_pool == []
    actions = [step.action for step in report.execution_trace]
    assert "search_results_filtered" in actions
    assert "no_relevant_sources" in actions
    assert report.total_sources_consulted == 0


def test_claim_from_irrelevant_source_is_insufficient_even_with_matching_text():
    evidence = Evidence(
        id="ev_irrelevant",
        source_title="The Dynamics of the Schrodinger-Newton System",
        source_type="arxiv",
        citation="arXiv:1603.03380v1",
        excerpt="The Schrodinger-Newton system describes a modified form of gravity coupled to quantum mechanics.",
    )
    claim = Claim(
        claim_id="c1",
        statement="The Schrodinger-Newton system describes a modified form of gravity coupled to quantum mechanics.",
        evidence_ids=["ev_irrelevant"],
        confidence=0.9,
    )
    report = ResearchReport(
        query="research about newton school of technology",
        research_topic="newton school technology",
        mode=ResearchMode.ONLINE,
        executive_summary="test",
        findings=[],
        evidence_pool=[evidence],
        claims=[claim],
        execution_trace=[],
        total_sources_consulted=1,
        total_retries=0,
    )
    checked = ClaimVerifier().verify_report(report)
    assert checked.claims[0].verification_status == "insufficient"


def test_hybrid_local_query_uses_topic_terms_to_retrieve_subject_pages(tmp_path):
    pdf_path = tmp_path / "n8n.pdf"
    pdf = canvas.Canvas(str(pdf_path), invariant=1)
    pdf.drawString(72, 740, "n8n Automate Anything Visually")
    pdf.drawString(72, 710, "Workflow automation connects apps and triggers actions.")
    pdf.showPage()
    pdf.save()

    from core.offline_analyzer import OfflinePDFAnalyzer
    analyzer = OfflinePDFAnalyzer()
    assert analyzer.index_pdf(str(pdf_path))["success"]
    evidence = analyzer.search_offline("workflow automation")
    assert evidence
    assert all(item.page_number == 1 for item in evidence)

def test_crossref_component_records_are_not_treated_as_research_papers():
    figure = _paper(
        "doi:10.7717/peerj-cs.1332/fig-1",
        "Figure 1: Workflow of home automation",
        "A workflow diagram for home automation systems.",
    )
    figure.item_type = "component"
    accepted, rejected = rank_relevant_papers([figure], "workflow automation")
    assert accepted == []
    assert rejected[0][0] is figure


def test_online_plan_always_includes_general_web_and_academic_tasks():
    class FakeLLM:
        def generate(self, **kwargs):
            return json.dumps({
                "subtasks": [{
                    "task_id": "academic",
                    "goal": "Find related academic literature",
                    "tool_name": "search_arxiv",
                    "query": "newton school technology",
                }]
            })

    plan = ResearchPlanner(FakeLLM()).create_plan(
        "research about Newton School of Technology",
        mode=ResearchMode.ONLINE,
    )
    assert plan[0].tool_name == "search_web"
    assert plan[0].query == "newton school technology"
    assert any(task.tool_name == "search_arxiv" for task in plan)


def test_web_relevance_threshold_accepts_exact_institution_and_rejects_collision():
    relevant = Paper(
        "web:school", "Newton School of Technology", [], "2026", "web",
        "https://example.edu/about",
        abstract="Newton School of Technology offers technology education.",
    )
    unrelated = Paper(
        "web:physics", "Schrodinger-Newton system", [], "2026", "web",
        "https://example.org/paper",
        abstract="A physics article about a modified quantum gravity system.",
    )
    accepted, rejected = rank_relevant_web_results(
        [unrelated, relevant], "newton school technology"
    )
    assert [item.paper_id for item, _ in accepted] == ["web:school"]
    assert [item.paper_id for item, _ in rejected] == ["web:physics"]


def test_non_substantive_source_metadata_and_boilerplate_are_rejected():
    from core.relevance import clean_evidence_excerpt, is_substantive_evidence

    title = "Healthcare Professionals Opinions on Artificial Intelligence in Preventing Cancer"
    assert not is_substantive_evidence(title, source_title=title)
    assert is_substantive_evidence(
        "Clinical studies report that artificial intelligence can support image analysis and earlier detection. "
        "The approach still requires careful external validation.",
        source_title=title,
    )
    cleaned = clean_evidence_excerpt(
        "Copyright 2024 IEEE. All rights reserved. "
        "The proposed method evaluates clinical image classification on multiple independent datasets. "
        "Permission to use this material is granted for personal use only."
    )
    assert "Copyright" not in cleaned
    assert "Permission to use" not in cleaned
    assert "clinical image classification" in cleaned


def test_pdf_excerpt_drops_a_leading_mid_sentence_fragment():
    from core.relevance import clean_evidence_excerpt

    cleaned = clean_evidence_excerpt(
        "supplies a steady-state output active power of 2.75 MW. "
        "The remaining power is supplied by the grid source(s). "
        "The system initially operates in steady-state."
    )
    lowercase_brand = clean_evidence_excerpt(
        "n8n connects apps and automates tasks using workflows. "
        "A workflow is a series of steps that runs automatically."
    )

    assert not cleaned.startswith("supplies a steady-state")
    assert "The remaining power is supplied by the grid source(s)." in cleaned
    assert "The system initially operates in steady-state." in cleaned
    assert lowercase_brand.startswith("n8n connects apps")


def test_pdf_keyword_front_matter_is_not_used_as_research_evidence():
    from core.relevance import clean_evidence_excerpt, is_substantive_evidence

    raw = (
        "Keywords— Battery Energy Storage System, Virtual Synchronous Generators, "
        "Virtual Inertia, Frequency Response, Renewable Energy Sources, Grid Stability, "
        "Droop Control I. INTRODUCTION Recently, a large amount of renewable energy "
        "sources have been introduced and connected to national power grids worldwide. "
        "This creates technical challenges for grid stability."
    )
    cleaned = clean_evidence_excerpt(raw)

    assert "Keywords" not in cleaned
    assert "Droop Control" not in cleaned
    assert "INTRODUCTION" not in cleaned
    assert cleaned.startswith("Recently, a large amount of renewable energy sources")
    assert is_substantive_evidence(cleaned, source_title="Battery Energy Storage System")
    assert clean_evidence_excerpt(
        "Index Terms— battery energy storage, grid stability, frequency response"
    ) == ""
    assert not is_substantive_evidence(
        "Keywords— Battery Energy Storage System, Grid Stability, Droop Control"
    )


def test_local_model_finding_must_be_supported_by_its_own_citations():
    relevant = Evidence(
        id="ev_healthcare",
        source_title="Artificial Intelligence in Healthcare",
        source_type="arxiv",
        citation="arXiv:2401.12345",
        excerpt=(
            "Artificial intelligence supports healthcare clinical imaging workflows "
            "in hospitals and may assist radiology review."
        ),
        url="https://arxiv.org/abs/2401.12345",
    )
    unrelated = Evidence(
        id="ev_surgery",
        source_title="Remote Surgery Survival Outcomes in Patients",
        source_type="arxiv",
        citation="arXiv:2402.12345",
        excerpt="Remote surgery improved survival outcomes in patients after treatment.",
        url="https://arxiv.org/abs/2402.12345",
    )

    class FakeLLM:
        _is_online = True

        def check_health(self):
            return {"online": True, "model_available": True, "active_model": "test-model"}

        def generate(self, **kwargs):
            self.source_payload = json.loads(
                kwargs["prompt"].split("Evidence excerpts: ", 1)[1].split(chr(10), 1)[0]
            )
            return json.dumps({
                "executive_summary": "A test summary.",
                "findings": [
                    {
                        "statement": "Remote surgery improved survival outcomes in patients after treatment.",
                        "evidence_ids": ["ev_healthcare"],
                    },
                    {
                        "statement": "Artificial intelligence supports healthcare clinical imaging workflows in hospitals.",
                        "evidence_ids": ["ev_healthcare"],
                    },
                ],
                "claims": [{
                    "statement": "Artificial intelligence supports healthcare clinical imaging workflows in hospitals.",
                    "evidence_ids": ["ev_healthcare"],
                }],
            })

    agent = AutonomousResearchAgent(ollama_client=FakeLLM())
    agent.research_topic = "healthcare artificial intelligence"
    agent._active_mode = ResearchMode.ONLINE
    result = agent._synthesize_with_local_model(
        "Healthcare artificial intelligence", [relevant, unrelated]
    )
    assert result is not None
    findings, claims = result
    assert len(findings) == 1
    assert "Artificial intelligence supports healthcare clinical imaging workflows" in findings[0]
    assert "Remote surgery" not in findings[0]
    assert claims[0].evidence_ids == ["ev_healthcare"]
    assert any(item["evidence_id"] == "ev_healthcare" for item in agent.llm.source_payload)


def test_local_model_uses_verified_extractive_claim_when_generated_claim_is_unsupported():
    evidence = Evidence(
        id="local_solar_1",
        source_title="Solar Energy Storage.pdf",
        source_type="local_pdf",
        citation="Solar Energy Storage.pdf, Page 2",
        excerpt=(
            "Solar photovoltaic cells convert sunlight into electrical energy. "
            "Battery storage systems can retain excess electricity for later use."
        ),
        page_number=2,
    )
    supported_sentence = "Solar photovoltaic cells convert sunlight into electrical energy."

    class FakeLLM:
        _is_online = True

        def check_health(self):
            return {"online": True, "model_available": True, "active_model": "test-model"}

        def generate(self, **kwargs):
            return json.dumps({
                "executive_summary": supported_sentence,
                "findings": [{
                    "statement": supported_sentence,
                    "evidence_ids": ["local_solar_1"],
                }],
                "claims": [{
                    "statement": "Solar energy systems guarantee continuous electricity in every climate.",
                    "evidence_ids": ["local_solar_1"],
                }],
            })

    agent = AutonomousResearchAgent(ollama_client=FakeLLM())
    agent.research_topic = "solar photovoltaic energy storage"
    agent._active_mode = ResearchMode.HYBRID

    result = agent._synthesize_with_local_model(
        "How do solar photovoltaic systems generate and store electricity?", [evidence]
    )

    assert result is not None
    findings, claims = result
    assert len(findings) == 1
    assert len(claims) == 1
    assert claims[0].statement == supported_sentence
    assert claims[0].evidence_ids == ["local_solar_1"]
    assert claims[0].verification_status == "verified"
    synthesis = next(
        step for step in agent.execution_trace if step.action == "local_model_synthesis"
    )
    assert synthesis.details["model_claims_rejected_unsupported"] == 1
    assert synthesis.details["extractive_claims_added"] == 1


def test_local_model_rejects_claim_with_any_unknown_evidence_id():
    evidence = Evidence(
        id="local_solar_1",
        source_title="Solar Energy Storage.pdf",
        source_type="local_pdf",
        citation="Solar Energy Storage.pdf, Page 2",
        excerpt="Solar photovoltaic cells convert sunlight into electrical energy.",
        page_number=2,
    )
    supported_sentence = "Solar photovoltaic cells convert sunlight into electrical energy."

    class FakeLLM:
        _is_online = True

        def check_health(self):
            return {"online": True, "model_available": True, "active_model": "test-model"}

        def generate(self, **kwargs):
            return json.dumps({
                "executive_summary": supported_sentence,
                "findings": [{
                    "statement": supported_sentence,
                    "evidence_ids": ["local_solar_1"],
                }],
                "claims": [{
                    "statement": supported_sentence,
                    "evidence_ids": ["local_solar_1", "invented_evidence_id"],
                }],
            })

    agent = AutonomousResearchAgent(ollama_client=FakeLLM())
    agent.research_topic = "solar photovoltaic energy"
    agent._active_mode = ResearchMode.HYBRID

    result = agent._synthesize_with_local_model(
        "How do solar photovoltaic cells work?", [evidence]
    )

    assert result is not None
    _, claims = result
    assert len(claims) == 1
    assert claims[0].statement == supported_sentence
    assert claims[0].evidence_ids == ["local_solar_1"]
    assert claims[0].verification_status == "verified"
    synthesis = next(
        step for step in agent.execution_trace if step.action == "local_model_synthesis"
    )
    assert synthesis.details["model_claims_rejected_invalid_references"] == 1
    assert synthesis.details["extractive_claims_added"] == 1


def test_offline_pdf_search_removes_publisher_boilerplate(tmp_path):
    from core.offline_analyzer import OfflinePDFAnalyzer

    pdf_path = tmp_path / "healthcare-ai.pdf"
    pdf = canvas.Canvas(str(pdf_path), invariant=1)
    pdf.drawString(72, 760, "Healthcare Artificial Intelligence Research")
    pdf.drawString(72, 730, "Copyright 2024 IEEE. All rights reserved.")
    pdf.drawString(
        72,
        700,
        "Healthcare artificial intelligence models can improve clinical image classification across multiple hospital datasets.",
    )
    pdf.drawString(
        72,
        670,
        "Researchers evaluated accuracy using independent patient cohorts and documented limitations in clinical deployment.",
    )
    pdf.showPage()
    pdf.save()

    analyzer = OfflinePDFAnalyzer()
    assert analyzer.index_pdf(str(pdf_path))["success"]
    evidence = analyzer.search_offline("healthcare artificial intelligence")
    assert evidence
    assert all("copyright" not in item.excerpt.casefold() for item in evidence)
    assert all("all rights reserved" not in item.excerpt.casefold() for item in evidence)
    assert any("clinical image classification" in item.excerpt for item in evidence)


def test_agent_cleans_provider_abstracts_before_adding_them_to_evidence():
    paper = Paper(
        paper_id="web:healthcare",
        title="Artificial Intelligence Applications in Healthcare",
        authors=[],
        published="2026",
        source="web",
        url="https://example.org/healthcare-ai",
        abstract=(
            "Copyright 2026 IEEE. All rights reserved. "
            "Artificial intelligence can support clinical image analysis across hospital datasets. "
            "Researchers evaluate model performance with independent patient cohorts."
        ),
    )

    class FakeLLM:
        _is_online = False

        def generate(self, **kwargs):
            return json.dumps({
                "subtasks": [{
                    "task_id": "web",
                    "goal": "Find general web research",
                    "tool_name": "search_web",
                    "query": "artificial intelligence healthcare",
                }]
            })

    class FakeClient:
        def search(self, *args, **kwargs):
            return ToolResult("ok", papers=[paper])

    agent = AutonomousResearchAgent(research_client=FakeClient(), ollama_client=FakeLLM())
    report = agent.run(
        "artificial intelligence healthcare",
        mode=ResearchMode.ONLINE,
        max_subtasks=1,
        auto_extract_top_pdf=False,
    )
    assert len(report.evidence_pool) == 1
    excerpt = report.evidence_pool[0].excerpt.casefold()
    assert "copyright" not in excerpt
    assert "all rights reserved" not in excerpt
    assert "clinical image analysis" in excerpt


def test_ieee_pdf_personal_use_and_permission_notice_is_removed():
    from core.relevance import clean_evidence_excerpt, is_substantive_evidence

    excerpt = (
        "DRAFT. © 2023 IEEE. Personal use of this material is permitted. "
        "Permission from IEEE must be obtained for all other uses, in any current "
        "or future media, including reprinting/republishing this material for advertising "
        "or promotional purposes, creating new collective works, for resale or redistribution "
        "to servers or lists, or reuse of any copyrighted component of this work. "
        "Abstract—Artificial intelligence models are increasingly finding applications "
        "in the field of medicine. This review analyzes explainable artificial intelligence "
        "methods used in healthcare and their implications for trustworthy clinical systems."
    )
    cleaned = clean_evidence_excerpt(excerpt)
    lowered = cleaned.casefold()
    assert "personal use of this material is permitted" not in lowered
    assert "permission from ieee" not in lowered
    assert "reprinting/republishing" not in lowered
    assert "advertising or promotional purposes" not in lowered
    assert "artificial intelligence models are increasingly" in lowered
    assert is_substantive_evidence(cleaned)


def test_ieee_permission_notice_alone_is_not_substantive_evidence():
    from core.relevance import clean_evidence_excerpt, is_substantive_evidence

    notice = (
        "Personal use of this material is permitted. Permission from IEEE must be obtained "
        "for all other uses, in any current or future media, including reprinting/republishing "
        "this material for advertising or promotional purposes."
    )
    assert clean_evidence_excerpt(notice) == ""
    assert not is_substantive_evidence(notice)
