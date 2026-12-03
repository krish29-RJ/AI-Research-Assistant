import json
import os
import stat
from pathlib import Path

from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from api import server
from core.agent import AutonomousResearchAgent
from core.offline_analyzer import OfflinePDFAnalyzer
from core.ollama_client import OllamaClient
from core.report_generator import ReportGenerator
from core.research_history import ResearchHistoryStore
from core.schemas import Claim, Evidence, ResearchMode, ResearchReport, SubTask
from core.searxng_runtime.manager import SearXNGRuntimeManager
from core.verification import ClaimVerifier
from research_tools.models import Paper, ToolError, ToolResult


def test_irrelevant_online_results_trigger_query_reformulation_retry():
    unrelated = Paper(
        paper_id="arxiv:9999.0001",
        title="Medieval Pottery Glazes in Northern Europe",
        authors=["Historian"],
        published="2020",
        source="arxiv",
        url="https://arxiv.org/abs/9999.0001",
        abstract="Ceramic glaze compositions from medieval kilns.",
    )
    relevant = Paper(
        paper_id="arxiv:2401.5555",
        title="Solar Energy Storage Using Lithium Batteries",
        authors=["Engineer"],
        published="2024",
        source="arxiv",
        url="https://arxiv.org/abs/2401.5555",
        abstract="Solar energy storage systems pair photovoltaic panels with lithium batteries.",
    )

    class RetryingClient:
        def __init__(self):
            self.queries = []

        def search(self, query, *, sources, limit):
            self.queries.append(query)
            if len(self.queries) == 1:
                return ToolResult("ok", papers=[unrelated])
            return ToolResult("ok", papers=[relevant])

    class FakeLLM:
        _is_online = False

        def generate(self, **kwargs):
            return json.dumps({"subtasks": []})

    client = RetryingClient()
    agent = AutonomousResearchAgent(research_client=client, ollama_client=FakeLLM())
    task = SubTask(
        task_id="t1",
        goal="Search solar storage",
        tool_name="search_arxiv",
        query="solar energy storage architecture",
        max_retries=2,
    )
    agent.research_topic = "solar energy storage"
    success, papers, retries = agent._execute_online_with_retry(task)

    assert success is True
    assert retries == 1
    assert len(client.queries) == 2
    assert client.queries[1] != client.queries[0]
    assert papers == [relevant]
    assert any(log.action == "autonomous_retry_decision" for log in agent.execution_trace)


def test_offline_retrieval_matches_stems_and_synonyms(tmp_path):
    pdf_path = tmp_path / "energy.pdf"
    pdf = canvas.Canvas(str(pdf_path), invariant=1)
    pdf.drawString(72, 740, "Photovoltaic arrays convert sunlight into usable electricity during daytime.")
    pdf.drawString(72, 720, "Modern accumulators store excess electricity for nighttime grid demand.")
    pdf.showPage()
    pdf.save()

    analyzer = OfflinePDFAnalyzer()
    indexed = analyzer.index_pdf(str(pdf_path))
    assert indexed["success"] is True

    # Uses different morphological forms and synonyms ("solar", "storing", "batteries")
    hits = analyzer.search_offline("explain solar power storing in batteries")
    assert len(hits) >= 1
    assert hits[0].page_number == 1


def test_claim_verifier_rejects_partial_invalid_evidence_and_matches_stems():
    verifier = ClaimVerifier()
    valid_ev = Evidence(
        id="ev_valid",
        source_title="Energy Storage Study",
        source_type="local_pdf",
        citation="energy.pdf, Page 2",
        excerpt="Batteries are storing solar energy efficiently across winter cycles.",
        page_number=2,
    )
    bad_ev = Evidence(
        id="ev_bad_page",
        source_title="Missing Page",
        source_type="local_pdf",
        citation="broken.pdf",
        excerpt="Batteries store solar energy.",
        page_number=None,
    )

    # Stemming matches "store"/"storing" and "energy"/"solar"
    good_claim = Claim(
        claim_id="c_good",
        statement="Batteries store solar energy efficiently.",
        evidence_ids=["ev_valid"],
    )
    assert verifier.verify_single_claim(good_claim, {"ev_valid": valid_ev}).verification_status == "verified"

    # If one of two cited evidence items lacks a physical PDF page, claim cannot be verified
    mixed_claim = Claim(
        claim_id="c_mixed",
        statement="Batteries store solar energy efficiently.",
        evidence_ids=["ev_valid", "ev_bad_page"],
    )
    assert (
        verifier.verify_single_claim(
            mixed_claim, {"ev_valid": valid_ev, "ev_bad_page": bad_ev}
        ).verification_status
        == "insufficient"
    )


def test_citation_replacement_handles_prefix_ids_cleanly():
    evidence = [
        Evidence(
            id=f"ev_{idx}",
            source_title=f"Paper {idx}",
            source_type="arxiv",
            citation=f"arXiv:2401.000{idx}",
            excerpt="Substantive research evidence sentence for citation test.",
        )
        for idx in range(1, 12)
    ]
    report = ResearchReport(
        query="Test",
        mode=ResearchMode.ONLINE,
        executive_summary="Summary",
        findings=["First finding [ev_1] and tenth finding [ev_10]."],
        evidence_pool=evidence,
        claims=[],
        execution_trace=[],
        total_sources_consulted=11,
        total_retries=0,
    )
    md = ReportGenerator.to_markdown(report)
    assert "First finding [1] and tenth finding [10]." in md
    assert "[1]0" not in md

    ui_html = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text(encoding="utf-8")
    assert "findingsList.innerHTML =" in ui_html
    assert "sortedSourceEntries" in ui_html


def test_plan_preview_respects_requested_research_depth(monkeypatch):
    server.agent.llm._is_online = False
    client = TestClient(server.app)

    plan_two = client.post(
        "/api/research/plan",
        json={"query": "quantum error correction", "mode": "online", "max_subtasks": 2},
    )
    plan_four = client.post(
        "/api/research/plan",
        json={"query": "quantum error correction", "mode": "online", "max_subtasks": 4},
    )
    assert plan_two.status_code == 200
    assert plan_four.status_code == 200
    assert len(plan_two.json()) == 2
    assert len(plan_four.json()) <= 4


def test_searxng_enable_disable_persists_and_controls_web_planning(tmp_path, monkeypatch):
    manager = SearXNGRuntimeManager(root_dir=tmp_path / "searxng")
    assert manager.is_enabled() is True

    disabled = manager.set_enabled(False)
    assert disabled["enabled"] is False
    assert manager.is_enabled() is False

    monkeypatch.setattr(server, "searxng_runtime", manager)
    server.agent.llm._is_online = False
    client = TestClient(server.app)

    plan = client.post(
        "/api/research/plan",
        json={"query": "solar storage", "mode": "online", "max_subtasks": 3},
    )
    assert plan.status_code == 200
    tools = [item["tool_name"] for item in plan.json()]
    assert "search_web" not in tools

    re_enabled = client.post("/api/runtime/searxng/settings", json={"enabled": True})
    assert re_enabled.status_code == 200
    assert manager.is_enabled() is True


def test_ollama_exact_model_tag_matching_and_uninstalled_model_rejection(monkeypatch):
    assert OllamaClient._matches_installed_model("qwen3.5:9b", ["qwen3.5:0.8b"]) is False
    assert OllamaClient._matches_installed_model("qwen3.5:9b", ["qwen3.5:9b"]) is True
    assert OllamaClient._matches_installed_model("llama3.2", ["llama3.2:latest"]) is True

    monkeypatch.setattr(
        server.ollama,
        "check_health",
        lambda: {"online": True, "available_models": ["qwen3.5:0.8b"], "active_model": "qwen3.5:9b", "model_available": False},
    )
    client = TestClient(server.app)
    resp = client.post(
        "/api/research/run",
        json={"query": "solar energy", "mode": "online", "model": "qwen3.5:9b"},
    )
    assert resp.status_code == 400
    assert "not installed" in resp.json()["detail"].lower()


def test_private_permissions_on_uploaded_pdf_and_sqlite_db(tmp_path):
    if os.name == "nt":
        return

    db_path = tmp_path / "private" / "history.sqlite3"
    store = ResearchHistoryStore(db_path)
    report = ResearchReport(
        query="Privacy check",
        mode=ResearchMode.OFFLINE_MAC,
        executive_summary="Summary",
        findings=["Finding"],
        evidence_pool=[],
        claims=[],
        execution_trace=[],
        total_sources_consulted=0,
        total_retries=0,
    )
    store.save(report)
    assert stat.S_IMODE(db_path.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(db_path.stat().st_mode) == 0o600

    sample = Path("examples/sample.pdf").read_bytes()
    client = TestClient(server.app)
    upload = client.post(
        "/api/research/upload-pdf",
        files={"file": ("private.pdf", sample, "application/pdf")},
    )
    assert upload.status_code == 200
    saved = Path(upload.json()["file_path"])
    try:
        assert stat.S_IMODE(saved.stat().st_mode) == 0o600
    finally:
        saved.unlink(missing_ok=True)


def test_end_to_end_search_download_extract_verify_and_report(tmp_path):
    pdf_path = tmp_path / "downloaded_paper.pdf"
    pdf = canvas.Canvas(str(pdf_path), invariant=1)
    pdf.drawString(72, 740, "Solar photovoltaic cells convert sunlight into electrical power.")
    pdf.drawString(72, 720, "Lithium battery storage preserves solar power for grid reliability.")
    pdf.showPage()
    pdf.save()

    paper = Paper(
        paper_id="arxiv:2401.7777",
        title="Solar Photovoltaic Storage Systems",
        authors=["Researcher"],
        published="2024",
        source="arxiv",
        url="https://arxiv.org/abs/2401.7777",
        abstract="Solar photovoltaic storage systems integrate battery storage with solar panels.",
        pdf_url="https://arxiv.org/pdf/2401.7777.pdf",
    )

    class EndToEndClient:
        def search(self, query, *, sources, limit):
            if sources == ("web",):
                return ToolResult(
                    "error",
                    errors=[ToolError("network_error", "Connection refused", "searxng", True)],
                )
            return ToolResult("ok", papers=[paper])

        def fetch_and_extract(self, target_paper, **options):
            from research_tools.pdf import extract_pdf
            return extract_pdf(str(pdf_path), paper_id=target_paper.paper_id, **options)

    class OfflineLLM:
        _is_online = False

        def generate(self, **kwargs):
            return json.dumps({
                "subtasks": [
                    {
                        "task_id": "t_arxiv",
                        "goal": "Search academic papers",
                        "tool_name": "search_arxiv",
                        "query": "solar photovoltaic storage systems",
                    }
                ]
            })

    agent = AutonomousResearchAgent(research_client=EndToEndClient(), ollama_client=OfflineLLM())
    report = agent.run(
        "solar photovoltaic storage systems",
        mode=ResearchMode.ONLINE,
        max_subtasks=2,
        auto_extract_top_pdf=True,
    )

    assert report.status == "completed"
    assert any(ev.source_type == "deep_pdf_chunk" and ev.page_number == 1 for ev in report.evidence_pool)
    assert any(c.verification_status == "verified" for c in report.claims)
    assert report.provider_notices
    assert "SearXNG" in report.provider_notices[0]
    assert "Based on" in report.executive_summary

    md = ReportGenerator.to_markdown(report)
    html = ReportGenerator.to_html(report)
    out_pdf = tmp_path / "final_report.pdf"
    ReportGenerator.to_pdf(report, str(out_pdf))

    assert "Page 1" in html or "page 1" in md
    assert "Source Notices" in md
    assert out_pdf.exists() and out_pdf.stat().st_size > 1000
