"""
Evidence and Claim Verification Engine.
Corresponds to the Analysis & Verification stage (Deekshith R).

Validates synthesized claims against the retrieved evidence pool:
- Verifies citations (page numbers, DOIs, arXiv IDs, and local documents).
- Assesses evidence support level (verified, conflicting, insufficient).
- Detects contradictions and adjusts confidence scores accordingly.
"""

from typing import List, Dict, Optional, Tuple
import re

from core.schemas import ResearchReport, Claim, Evidence, ExecutionLog


class ClaimVerifier:
    """
    Evaluates claims synthesized by the research agent against the retrieved evidence pool.
    """

    CONTRADICTION_TERMS = {
        "contradicts", "refutes", "disproves", "fails to replicate",
        "in contrast", "however", "no evidence", "unsupported", "disagrees",
        "conflicts with", "inconsistent", "opposite effect", "negative result"
    }

    SUPPORT_TERMS = {
        "demonstrates", "confirms", "shows", "proves", "indicates",
        "supports", "establishes", "validates", "reports", "observed"
    }

    def verify_report(self, report: ResearchReport) -> ResearchReport:
        """
        Verify all claims within a ResearchReport and update their status and confidence.
        """
        evidence_map: Dict[str, Evidence] = {ev.id: ev for ev in report.evidence_pool}
        verified_claims: List[Claim] = []

        for claim in report.claims:
            updated_claim = self.verify_single_claim(claim, evidence_map)
            verified_claims.append(updated_claim)

        report.claims = verified_claims

        # Log verification summary into execution trace
        verified_count = sum(1 for c in report.claims if c.verification_status == "verified")
        conflicting_count = sum(1 for c in report.claims if c.verification_status == "conflicting")
        insufficient_count = sum(1 for c in report.claims if c.verification_status == "insufficient")

        report.execution_trace.append(ExecutionLog(
            step_number=len(report.execution_trace) + 1,
            action="claims_verified",
            details={
                "total_claims": len(report.claims),
                "verified": verified_count,
                "conflicting": conflicting_count,
                "insufficient": insufficient_count
            }
        ))

        return report

    def verify_single_claim(self, claim: Claim, evidence_map: Dict[str, Evidence]) -> Claim:
        """
        Verify an individual claim against its referenced evidence passages.
        """
        if not claim.evidence_ids:
            claim.verification_status = "insufficient"
            claim.confidence = min(claim.confidence, 0.20)
            return claim

        referenced_evidence: List[Evidence] = [
            evidence_map[ev_id] for ev_id in claim.evidence_ids if ev_id in evidence_map
        ]

        if not referenced_evidence:
            claim.verification_status = "insufficient"
            claim.confidence = 0.15
            return claim

        # Citation validation check
        has_valid_citations = all(self._validate_citation(ev) for ev in referenced_evidence)

        # Content support and contradiction analysis
        is_conflicting = False
        supported_passages = 0

        for ev in referenced_evidence:
            excerpt_lower = ev.excerpt.lower()
            
            # Check for conflicting or refuting language
            if any(term in excerpt_lower for term in self.CONTRADICTION_TERMS):
                is_conflicting = True

            # Calculate content relevance overlap
            claim_words = set(re.findall(r"\b[a-zA-Z]{4,}\b", claim.statement.lower()))
            excerpt_words = set(re.findall(r"\b[a-zA-Z]{4,}\b", excerpt_lower))

            common_terms = claim_words.intersection(excerpt_words)
            if len(common_terms) >= 2 or ev.relevance_score >= 0.75:
                supported_passages += 1

        if is_conflicting:
            claim.verification_status = "conflicting"
            claim.confidence = max(0.25, claim.confidence * 0.5)
        elif supported_passages > 0 and has_valid_citations:
            claim.verification_status = "verified"
            # Boost confidence slightly based on high citation precision
            claim.confidence = min(0.98, max(claim.confidence, 0.90))
        else:
            claim.verification_status = "insufficient"
            claim.confidence = min(claim.confidence, 0.40)

        return claim

    def _validate_citation(self, evidence: Evidence) -> bool:
        """
        Validate whether the evidence citation contains verifiable page numbers, DOIs, or titles.
        """
        if evidence.source_type in ("deep_pdf_chunk", "local_pdf"):
            # Ensure physical page number is present and valid
            return evidence.page_number is not None and evidence.page_number > 0
        if evidence.source_type == "crossref":
            return bool(evidence.doi or evidence.citation)
        if evidence.source_type == "arxiv":
            return bool(evidence.citation or evidence.url)
        return bool(evidence.citation)
