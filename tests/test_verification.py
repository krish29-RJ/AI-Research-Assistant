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
    assert verified_report.claims[0].confidence == 0.8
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
            source_title="Algorithm Speedup Replication Studies",
            source_type="arxiv",
            citation="arXiv:2301.0001",
            excerpt="Our algorithm replication fails to replicate any meaningful speedup and contradicts previous claims.",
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


@pytest.mark.parametrize(
    "claim_text,evidence_text",
    [
        (
            "The treatment does not improve survival in patients.",
            "The treatment improves survival in patients.",
        ),
    ],
)
def test_verifier_flags_matching_words_with_opposite_polarity(claim_text, evidence_text):
    evidence = Evidence(
        id="ev_polarity",
        source_title="Clinical outcomes study",
        source_type="arxiv",
        citation="arXiv:2401.12345",
        excerpt=evidence_text,
    )
    claim = Claim(
        claim_id="claim_polarity",
        statement=claim_text,
        evidence_ids=["ev_polarity"],
        confidence=0.9,
    )

    checked = ClaimVerifier().verify_single_claim(claim, {evidence.id: evidence})
    assert checked.verification_status == "conflicting"


def test_verifier_does_not_call_matching_no_evidence_statement_a_conflict():
    evidence = Evidence(
        id="ev_no_harm",
        source_title="Safety study",
        source_type="crossref",
        citation="DOI:10.1000/182",
        doi="10.1000/182",
        excerpt="The paper reports no evidence of harmful effects.",
    )
    claim = Claim(
        claim_id="claim_no_harm",
        statement="The paper reports no evidence of harmful effects.",
        evidence_ids=["ev_no_harm"],
        confidence=0.8,
    )

    checked = ClaimVerifier().verify_single_claim(claim, {evidence.id: evidence})
    assert checked.verification_status == "verified"

def test_verifier_rejects_explicitly_labeled_synthetic_demo_source():
    evidence = Evidence(
        id="ev_demo",
        source_title="sample.pdf",
        source_type="local_pdf",
        citation="sample.pdf, Page 1",
        page_number=1,
        excerpt=(
            "Solar panels convert sunlight into electricity. "
            "Synthetic demonstration content; not a research source."
        ),
    )
    claim = Claim(
        claim_id="claim_demo",
        statement="Solar panels convert sunlight into electricity.",
        evidence_ids=["ev_demo"],
        confidence=0.9,
    )

    checked = ClaimVerifier().verify_single_claim(claim, {evidence.id: evidence})
    assert checked.verification_status == "insufficient"
    assert checked.confidence <= 0.15


def test_verifier_rejects_subject_and_predicate_combined_from_separate_sentences():
    evidence = Evidence(
        id="ev_solar_battery",
        source_title="Solar generation and battery storage study",
        source_type="local_pdf",
        citation="Solar generation and battery storage study, Page 1",
        page_number=1,
        excerpt=(
            "Solar photovoltaic generation varies with sunlight intensity and weather conditions. "
            "Battery energy storage systems retain excess electricity during periods of high generation."
        ),
    )
    claim = Claim(
        claim_id="claim_subject_shift",
        statement=(
            "Battery storage systems vary with sunlight intensity and weather conditions, "
            "retaining excess electricity during high generation periods."
        ),
        evidence_ids=["ev_solar_battery"],
        confidence=0.9,
    )

    checked = ClaimVerifier().verify_single_claim(claim, {evidence.id: evidence})
    assert checked.verification_status == "insufficient"


def test_verifier_treats_negation_inside_leading_condition_separately_from_main_claim():
    evidence = Evidence(
        id="ev_grid_import",
        source_title="Optimal sizing of solar photovoltaic and lithium battery storage",
        source_type="deep_pdf_chunk",
        citation="Optimal sizing of solar photovoltaic and lithium battery storage, Page 6",
        page_number=6,
        excerpt=(
            "GRID ELECTRICITY IMPORT When both generation and storage cannot meet the demand, "
            "grid electricity is imported to meet the demand. Eq. (12) says the grid electricity "
            "import is equal to the unmet demand energy minus the remaining energy that can be "
            "extracted from storage. Grid electricity is only imported when there is excess "
            "demand and storage is about to empty. Otherwise, the system has enough stored energy "
            "or surplus generation to cover the demand, and electricity import is zero."
        ),
    )
    claim = Claim(
        claim_id="claim_grid_import",
        statement=(
            "When both generation and storage cannot meet demand, grid electricity is imported "
            "to meet demand."
        ),
        evidence_ids=["ev_grid_import"],
        confidence=0.8,
    )

    checked = ClaimVerifier().verify_single_claim(claim, {evidence.id: evidence})
    assert checked.verification_status == "verified"


def test_verifier_still_detects_negation_in_conditional_main_proposition():
    evidence = Evidence(
        id="ev_treatment",
        source_title="Clinical outcomes study",
        source_type="arxiv",
        citation="arXiv:2401.12345",
        excerpt=(
            "When patients receive treatment, the treatment improves survival in patients."
        ),
    )
    claim = Claim(
        claim_id="claim_conditional_polarity",
        statement=(
            "When patients receive treatment, the treatment does not improve survival in patients."
        ),
        evidence_ids=["ev_treatment"],
        confidence=0.9,
    )

    checked = ClaimVerifier().verify_single_claim(claim, {evidence.id: evidence})
    assert checked.verification_status == "conflicting"


@pytest.mark.parametrize(
    "claim_statement",
    [
        (
            "In the described grid configuration, battery storage increases the renewable "
            "share of electricity delivered to consumers."
        ),
        (
            "In the described grid configuration, battery storage does not increase the renewable "
            "share of electricity delivered to consumers."
        ),
    ],
)
def test_verifier_detects_both_sides_of_conflict_after_pdf_line_wrapping(claim_statement):
    evidence = Evidence(
        id="ev_wrapped_conflict",
        source_title="Battery energy storage and renewable electricity grids",
        source_type="local_pdf",
        citation="Battery energy storage and renewable electricity grids, Page 2",
        page_number=2,
        excerpt=(
            "Control Outcomes in the Described Grid Configuration\n"
            "In the described grid configuration, battery storage increases the renewable share "
            "of electricity deliver\ned to consumers.\n"
            "In the described grid configuration, battery storage does not increase the renewable "
            "share of electricity\n delivered to consumers."
        ),
    )
    claim = Claim(
        claim_id="claim_wrapped_conflict",
        statement=claim_statement,
        evidence_ids=[evidence.id],
        confidence=0.9,
    )

    checked = ClaimVerifier().verify_single_claim(claim, {evidence.id: evidence})
    assert checked.verification_status == "conflicting"
