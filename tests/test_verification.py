import pytest
from core.schemas import ResearchReport, Claim, Evidence, ResearchMode
from core.verification import ClaimVerifier


def test_claim_verification_success():
    verifier = ClaimVerifier()
    evidence = [
        Evidence(
            id="ev_1",
            source_title="Advances in Photovoltaics",
            source_type="deep_pdf_chunk",
            citation="Advances in Photovoltaics, Page 4",
            excerpt="Empirical testing demonstrates solar cell efficiency gains under concentrated sunlight.",
            page_number=4,
            relevance_score=0.95
        )
    ]
    claims = [
        Claim(
            claim_id="claim_1",
            statement="Solar cell efficiency demonstrates notable gains under concentrated sunlight.",
            evidence_ids=["ev_1"],
            confidence=0.8,
            verification_status="unverified"
        )
    ]
    report = ResearchReport(
        query="Solar cell efficiency",
        mode=ResearchMode.ONLINE,
        executive_summary="Summary",
        findings=["Efficiency gains observed"],
        evidence_pool=evidence,
        claims=claims,
        execution_trace=[],
        total_sources_consulted=1,
        total_retries=0
    )

    verified_report = verifier.verify_report(report)
    assert verified_report.claims[0].verification_status == "verified"
    assert verified_report.claims[0].confidence >= 0.90
    assert any(log.action == "claims_verified" for log in verified_report.execution_trace)


def test_claim_verification_insufficient():
    verifier = ClaimVerifier()
    claims = [
        Claim(
            claim_id="claim_2",
            statement="Unsubstantiated speculative assertion with no evidence.",
            evidence_ids=[],
            confidence=0.9,
            verification_status="unverified"
        )
    ]
    report = ResearchReport(
        query="Speculation",
        mode=ResearchMode.ONLINE,
        executive_summary="Summary",
        findings=[],
        evidence_pool=[],
        claims=claims,
        execution_trace=[],
        total_sources_consulted=0,
        total_retries=0
    )

    verified_report = verifier.verify_report(report)
    assert verified_report.claims[0].verification_status == "insufficient"
    assert verified_report.claims[0].confidence <= 0.20


def test_claim_verification_conflicting():
    verifier = ClaimVerifier()
    evidence = [
        Evidence(
            id="ev_neg",
            source_title="Replication Studies",
            source_type="arxiv",
            citation="arXiv:2301.0001",
            excerpt="In contrast, our replication fails to replicate any meaningful speedup and contradicts previous claims.",
            relevance_score=0.90
        )
    ]
    claims = [
        Claim(
            claim_id="claim_3",
            statement="Algorithm achieves 10x speedup across all hardware architectures.",
            evidence_ids=["ev_neg"],
            confidence=0.90,
            verification_status="unverified"
        )
    ]
    report = ResearchReport(
        query="Algorithm speedup",
        mode=ResearchMode.ONLINE,
        executive_summary="Summary",
        findings=[],
        evidence_pool=evidence,
        claims=claims,
        execution_trace=[],
        total_sources_consulted=1,
        total_retries=0
    )

    verified_report = verifier.verify_report(report)
    assert verified_report.claims[0].verification_status == "conflicting"
    assert verified_report.claims[0].confidence < 0.60
