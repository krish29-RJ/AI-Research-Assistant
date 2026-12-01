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
