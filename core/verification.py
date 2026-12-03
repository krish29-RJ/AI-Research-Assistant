"""Conservative evidence-to-claim checks (not scientific peer review)."""

from typing import List, Dict
import re
from urllib.parse import urlsplit

from core.schemas import ResearchReport, Claim, Evidence, ExecutionLog
from core.relevance import clean_evidence_excerpt, evidence_relevance_score, is_substantive_evidence, stem_token


class ClaimVerifier:
    """Check citation presence, lexical support and obvious polarity conflicts."""

    STOP_WORDS = {
        "about", "after", "also", "among", "been", "being", "between", "could",
        "does", "from", "into", "more", "most", "over", "such", "than", "that",
        "their", "there", "these", "they", "this", "those", "through", "under",
        "using", "were", "what", "when", "where", "which", "while", "with",
        "would", "your", "the", "and", "for", "are", "was", "has", "have",
        "had", "its", "our", "out", "can", "may", "source", "reports",
        "paper", "study", "shows", "showed", "states", "stated",
    }
    NEGATION_WORDS = {
        "not", "no", "never", "neither", "nor", "without", "cannot", "cant",
        "isnt", "arent", "wasnt", "werent", "doesnt", "didnt", "wont",
        "wouldnt", "couldnt", "shouldnt", "fails", "failed", "failure",
        "lack", "lacks", "lacking", "absence", "absent",
    }
    CONTRADICTION_CUES = (
        "contradicts", "contradicted", "refutes", "refuted", "disproves",
        "disproved", "fails to replicate", "failed to replicate",
        "does not support", "do not support", "inconsistent with",
        "opposite effect",
    )
    SYNTHETIC_MARKERS = (
        "synthetic demonstration content",
        "not a research source",
        "synthetic test fixture",
        "fabricated demonstration",
    )

    def verify_report(self, report: ResearchReport) -> ResearchReport:
        evidence_map: Dict[str, Evidence] = {ev.id: ev for ev in report.evidence_pool}
        research_topic = report.research_topic or report.query
        report.claims = [
            self.verify_single_claim(claim, evidence_map, research_topic=research_topic)
            for claim in report.claims
        ]
        report.execution_trace.append(ExecutionLog(
            step_number=len(report.execution_trace) + 1,
            action="claims_verified",
            details={
                "total_claims": len(report.claims),
                "verified": sum(c.verification_status == "verified" for c in report.claims),
                "conflicting": sum(c.verification_status == "conflicting" for c in report.claims),
                "insufficient": sum(c.verification_status == "insufficient" for c in report.claims),
                "method": "substantive-passage, citation, lexical-overlap, source-relevance and polarity heuristics",
                "note": "Includes source-topic relevance, citation and text checks; not independent peer review or proof of scientific truth.",
            },
        ))
        return report

    def verify_single_claim(
        self, claim: Claim, evidence_map: Dict[str, Evidence], research_topic: str | None = None
    ) -> Claim:
        """Mark a claim supported only when non-synthetic cited text matches its wording."""
        if not claim.evidence_ids:
            return self._set_status(claim, "insufficient", 0.20)

        referenced = [evidence_map[eid] for eid in claim.evidence_ids if eid in evidence_map]
        if len(referenced) != len(set(claim.evidence_ids)) or not referenced:
            return self._set_status(claim, "insufficient", 0.15)

        # Every cited source must be non-synthetic, substantive, topic-relevant,
        # and carry a valid citation (including physical PDF page when applicable).
        usable = [
            ev for ev in referenced
            if not self._is_synthetic(ev) and is_substantive_evidence(ev.excerpt, source_title=ev.source_title)
        ]
        if len(usable) != len(referenced):
            return self._set_status(claim, "insufficient", 0.15)

        # Source relevance is a separate prerequisite from claim-to-passage matching.
        if research_topic:
            relevant = [
                ev for ev in usable
                if (
                    ev.source_type not in ("arxiv", "crossref", "deep_pdf_chunk", "web")
                    or evidence_relevance_score(
                        ev.source_title, ev.excerpt, research_topic
                    ) >= (0.35 if ev.source_type == "web" else 0.70)
                )
            ]
            if len(relevant) != len(usable):
                return self._set_status(claim, "insufficient", 0.20)
            usable = relevant

        if not all(self._validate_citation(ev) for ev in usable):
            return self._set_status(claim, "insufficient", 0.35)

        claim_words = self._content_words(claim.statement)
        if not claim_words:
            return self._set_status(claim, "insufficient", 0.20)

        supported = False
        conflicting = False
        claim_negated = self._is_negated(claim.statement)
        claim_has_cue = self._has_contradiction_cue(claim.statement)

        for evidence in usable:
            cleaned_excerpt = clean_evidence_excerpt(evidence.excerpt)
            for sentence in self._sentences(cleaned_excerpt):
                excerpt_words = self._content_words(sentence)
                common = claim_words.intersection(excerpt_words)
                coverage = len(common) / max(len(claim_words), 1)

                evidence_has_cue = self._has_contradiction_cue(sentence)
                # Explicit refutation language plus a shared topic term can flag a
                # contradiction even when the wording differs substantially.
                if evidence_has_cue and not claim_has_cue and common:
                    conflicting = True
                    continue

                if len(common) < 3 or coverage < 0.35:
                    continue

                # A matching proposition with opposite polarity is a conflict, not a match.
                if claim_negated != self._is_negated(sentence):
                    conflicting = True
                    continue

                supported = True

        if conflicting:
            return self._set_status(claim, "conflicting", 0.40)
        if supported:
            claim.verification_status = "verified"
            claim.confidence = min(0.90, max(claim.confidence, 0.70))
            return claim
        return self._set_status(claim, "insufficient", 0.40)

    @staticmethod
    def _set_status(claim: Claim, status: str, maximum_confidence: float) -> Claim:
        claim.verification_status = status
        claim.confidence = min(claim.confidence, maximum_confidence)
        return claim

    @classmethod
    def _is_synthetic(cls, evidence: Evidence) -> bool:
        text = f"{evidence.source_title} {evidence.citation} {evidence.excerpt}".casefold()
        return any(marker in text for marker in cls.SYNTHETIC_MARKERS)

    @staticmethod
    def _sentences(text: str) -> list[str]:
        parts = re.split(r"(?<=[.!?])\s+|\n+", text.strip())
        return [part.strip() for part in parts if part.strip()] or [text]

    @classmethod
    def _content_words(cls, text: str) -> set[str]:
        stems = set()
        for word in re.findall(r"\b[a-zA-Z]{3,}\b", text.casefold()):
            if word in cls.STOP_WORDS or word in cls.NEGATION_WORDS:
                continue
            stemmed = stem_token(word)
            if stemmed:
                stems.add(stemmed)
        return stems

    @classmethod
    def _is_negated(cls, text: str) -> bool:
        words = re.findall(r"\b[a-zA-Z]+\b", text.casefold())
        if any(word in cls.NEGATION_WORDS for word in words):
            return True
        normalized = re.sub(r"[^a-z ]+", " ", text.casefold())
        return any(phrase in normalized for phrase in (
            "no evidence", "absence of", "lack of", "free of",
        ))

    @classmethod
    def _has_contradiction_cue(cls, text: str) -> bool:
        normalized = re.sub(r"\s+", " ", text.casefold())
        return any(cue in normalized for cue in cls.CONTRADICTION_CUES)

    @staticmethod
    def _validate_citation(evidence: Evidence) -> bool:
        if evidence.source_type in ("deep_pdf_chunk", "local_pdf"):
            return (
                evidence.page_number is not None
                and evidence.page_number > 0
                and bool(evidence.source_title.strip())
                and bool(evidence.citation.strip())
            )
        if evidence.source_type == "crossref":
            doi = (evidence.doi or "").strip()
            return bool(re.fullmatch(r"10\.\d{4,9}/\S+", doi, flags=re.I))
        if evidence.source_type == "arxiv":
            locator = f"{evidence.citation} {evidence.url or ''}"
            return bool(re.search(r"(?:arxiv:)?\d{4}\.\d{4,5}(?:v\d+)?", locator, flags=re.I))
        if evidence.source_type == "web":
            try:
                parsed = urlsplit(evidence.url or "")
            except ValueError:
                return False
            return (
                parsed.scheme in ("http", "https")
                and bool(parsed.hostname)
                and parsed.username is None
                and parsed.password is None
                and bool(evidence.source_title.strip())
                and bool(evidence.citation.strip())
            )
        return bool(evidence.citation.strip() and evidence.source_title.strip())
