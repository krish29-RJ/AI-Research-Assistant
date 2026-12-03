import os
import pytest
from core.schemas import ResearchReport, Claim, Evidence, ResearchMode
from core.report_generator import ReportGenerator


@pytest.fixture
def sample_report():
    evidence = [
        Evidence(
            id="ev_test",
            source_title="Transformer Networks",
            source_type="arxiv",
            citation="arXiv:1706.03762",
            excerpt="Self-attention mechanisms allow modeling dependencies regardless of sequence distance.",
            doi="10.48550/arXiv.1706.03762",
            url="https://arxiv.org/abs/1706.03762",
            page_number=2,
            publication_type="journal-article",
            relevance_score=0.85
        )
    ]
    claims = [
        Claim(
            claim_id="claim_1",
            statement="Self-attention mechanisms capture long-range dependencies.",
            evidence_ids=["ev_test"],
            confidence=0.95,
            verification_status="verified"
        )
    ]
    return ResearchReport(
        query="Self-attention mechanisms",
        research_topic="self attention",
        mode=ResearchMode.ONLINE,
        executive_summary="Comprehensive survey of attention mechanisms.",
        findings=["Self-attention simplifies sequential computation."],
        evidence_pool=evidence,
        claims=claims,
        execution_trace=[],
        total_sources_consulted=1,
        total_retries=0
    )


def test_markdown_report_generation(sample_report):
    md = ReportGenerator.to_markdown(sample_report)
    assert "# Research Report: Self-attention mechanisms" in md
    assert "## Executive Summary" in md
    assert "## Claim Assessment" in md
    assert "claim_1" not in md
    assert "TEXTUALLY SUPPORTED (HEURISTIC)" in md
    assert "[1]" in md
    assert "Confidence" not in md
    assert "**Research topic:** self attention" in md
    assert "**Publication type:** journal-article" in md
    assert "**Passage relevance (heuristic):** 85%" in md


def test_html_report_generation(sample_report):
    html = ReportGenerator.to_html(sample_report)
    assert "<!DOCTYPE html>" in html
    assert "Self-attention mechanisms" in html
    assert "supported" in html
    assert "ev_test" not in html
    assert "TEXTUALLY SUPPORTED (HEURISTIC)" in html
    assert "Research Report" in html
    assert "self attention" in html
    assert "journal-article" in html
    assert "Passage relevance (heuristic)" not in html


def test_pdf_report_generation(sample_report, tmp_path):
    pdf_out = tmp_path / "test_report.pdf"
    ReportGenerator.to_pdf(sample_report, str(pdf_out))
    assert os.path.exists(pdf_out)
    assert os.path.getsize(pdf_out) > 1000
    from pypdf import PdfReader
    pdf_text = " ".join(page.extract_text() or "" for page in PdfReader(str(pdf_out)).pages)
    assert "self attention" in pdf_text
    assert "journal-article" in pdf_text
    assert "TEXTUALLY SUPPORTED" in " ".join(pdf_text.split())
    assert "ev_test" not in pdf_text


def test_export_uses_numbered_refs_and_includes_all_sources(tmp_path):
    evidence = [
        Evidence(
            id=f"internal_id_{index}",
            source_title=f"Research source {index}",
            source_type="web",
            citation=f"Web source {index}",
            excerpt=(
                f"This research source evaluates healthcare artificial intelligence methods "
                f"and reports evidence from independent clinical datasets for group {index}."
            ),
            url=f"https://example.org/source/{index}",
            relevance_score=0.55,
        )
        for index in range(1, 11)
    ]
    report = ResearchReport(
        query="Healthcare artificial intelligence",
        research_topic="healthcare artificial intelligence",
        mode=ResearchMode.ONLINE,
        executive_summary="Ten sources were collected for this test.",
        findings=[
            "The source comparison includes ten records [internal_id_1, internal_id_10]."
        ],
        evidence_pool=evidence,
        claims=[
            Claim(
                claim_id="internal_claim_1",
                statement="Healthcare artificial intelligence was discussed across sources.",
                evidence_ids=["internal_id_1", "internal_id_10"],
                verification_status="insufficient",
            )
        ],
        execution_trace=[],
        total_sources_consulted=10,
        total_retries=0,
    )
    markdown = ReportGenerator.to_markdown(report)
    html = ReportGenerator.to_html(report)
    pdf_path = tmp_path / "ten-sources.pdf"
    ReportGenerator.to_pdf(report, str(pdf_path))
    from pypdf import PdfReader

    pdf_text = " ".join(page.extract_text() or "" for page in PdfReader(str(pdf_path)).pages)
    for output in (markdown, html, pdf_text):
        assert "internal_id_1" not in output
        assert "internal_claim_1" not in output
        assert "[1]" in output
        assert "[10]" in output
        assert "Research source 10" in output


def test_pdf_preserves_scientific_unicode_and_escapes_untrusted_content(
    sample_report, tmp_path
):
    from pypdf import PdfReader

    report = sample_report.model_copy(deep=True)
    special = "Alpha β, μm, ΔT ≥ 5 °C — “quoted” <tag> & ampersand"
    report.query = "Research: A & B <topic> “quoted”"
    report.executive_summary = special
    report.findings = ["Finding references ev_test with " + special]
    report.claims[0].statement = "Claim <safe> & precise: " + special
    report.evidence_pool[0].source_title = "<script>alert(1)</script> & results"
    report.evidence_pool[0].excerpt = special
    report.evidence_pool[0].url = "javascript:alert(1)"
    report.provider_notices = ["Provider note: " + special]

    markdown = ReportGenerator.to_markdown(report)
    html = ReportGenerator.to_html(report)
    pdf_path = tmp_path / "unicode-report.pdf"
    ReportGenerator.to_pdf(report, str(pdf_path))
    pdf_text = " ".join(page.extract_text() or "" for page in PdfReader(str(pdf_path)).pages)

    for char in ("β", "μ", "Δ", "≥", "°", "—", "“"):
        assert char in pdf_text
        assert char in markdown
        assert char in html
    assert "<script>" not in html
    assert "javascript:" not in html
    assert "javascript:" not in markdown
    assert "ev_test" not in pdf_text


def test_multi_page_pdf_contains_late_sources_claims_and_notices(tmp_path):
    from pypdf import PdfReader

    evidence = [
        Evidence(
            id=f"ev_{index}",
            source_title=f"Independent research source {index}",
            source_type="web",
            citation=f"Source citation {index}",
            excerpt=(
                f"Source {index} reports findings about evidence-grounded research, "
                "independent evaluation datasets, reproducibility and quantitative "
                "measurements. " * 20
            ),
            url=f"https://example.org/papers/{index}",
            page_number=index,
            relevance_score=0.8,
        )
        for index in range(1, 23)
    ]
    claims = [
        Claim(
            claim_id=f"claim_{index}",
            statement=f"Claim {index} summarizes an independently measured result.",
            evidence_ids=[f"ev_{index}", f"ev_{index + 1}"],
            verification_status="verified",
        )
        for index in range(1, 21)
    ]
    report = ResearchReport(
        query="Long-form evidence synthesis",
        research_topic="evidence synthesis",
        mode=ResearchMode.ONLINE,
        executive_summary="A long report summary. " * 80,
        findings=[f"Finding {index} is supported by evidence ev_{index}." for index in range(1, 23)],
        evidence_pool=evidence,
        claims=claims,
        execution_trace=[],
        total_sources_consulted=len(evidence),
        total_retries=2,
        provider_notices=["Final provider notice survives pagination."],
    )
    output = tmp_path / "multi-page-report.pdf"
    ReportGenerator.to_pdf(report, str(output))
    reader = PdfReader(str(output))
    extracted = " ".join(page.extract_text() or "" for page in reader.pages)

    assert len(reader.pages) >= 3
    assert "Independent research source 1" in extracted
    assert "Independent research source 22" in extracted
    assert "Claim 20" in extracted
    assert "Final provider notice survives pagination." in extracted
    assert "Method and Limitations" in extracted


def test_empty_report_exports_explicitly_show_no_claims_or_sources(sample_report, tmp_path):
    from pypdf import PdfReader

    report = sample_report.model_copy(deep=True)
    report.claims = []
    report.evidence_pool = []
    report.findings = []

    markdown = ReportGenerator.to_markdown(report)
    html = ReportGenerator.to_html(report)
    output = tmp_path / "empty-report.pdf"
    ReportGenerator.to_pdf(report, str(output))
    pdf_text = " ".join(page.extract_text() or "" for page in PdfReader(str(output)).pages)

    for exported in (markdown, html, pdf_text):
        assert "No claims were assessed." in exported
        assert "No sources were retrieved." in exported
        assert "No evidence-backed findings were produced." in exported
