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
            page_number=2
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
    assert "## Verified Claims" in md
    assert "claim_1" in md
    assert "VERIFIED" in md


def test_html_report_generation(sample_report):
    html = ReportGenerator.to_html(sample_report)
    assert "<!DOCTYPE html>" in html
    assert "Self-attention mechanisms" in html
    assert "badge-verified" in html
    assert "ev_test" in html


def test_pdf_report_generation(sample_report, tmp_path):
    pdf_out = tmp_path / "test_report.pdf"
    ReportGenerator.to_pdf(sample_report, str(pdf_out))
    assert os.path.exists(pdf_out)
    assert os.path.getsize(pdf_out) > 1000
