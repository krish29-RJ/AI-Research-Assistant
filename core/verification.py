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
    PREDICATE_LEMMAS = {
        "achieve", "affect", "allow", "apply", "assess", "associate",
        "calculate", "cause", "change", "compare", "convert", "correlate",
        "decrease", "demonstrate", "depend", "describe", "detect", "determine",
        "develop", "differ", "discuss", "enable", "evaluate", "explain", "fail",
        "find", "focus", "generate", "give", "grow", "help", "identify",
        "improve", "increase", "indicate", "influence", "import", "include",
        "inhibit", "interact", "investigate", "lead", "limit", "maintain",
        "make", "measure", "meet", "model", "need", "observe", "occur", "offer",
        "optimize", "perform", "predict", "present", "prevent", "produce",
        "provide", "reduce", "remain", "report", "represent", "require",
        "result", "retain", "review", "rise", "show", "solve", "store",
        "support", "suggest", "test", "use", "vary", "work",
        "guarantee", "ensure",
    }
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
                "method": "substantive-passage, citation, source-relevance, sentence-local subject/action anchors and condition-scoped polarity heuristics",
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
        claim_main_clause = self._main_proposition(claim.statement)
        claim_negated = self._is_negated(claim_main_clause)
        claim_anchors = self._anchor_words(claim_main_clause)
        claim_has_cue = self._has_contradiction_cue(claim.statement)

        for evidence in usable:
            cleaned_excerpt = clean_evidence_excerpt(evidence.excerpt)
            for sentence in self._sentences(cleaned_excerpt):
                excerpt_words = self._content_words(sentence)
                common = claim_words.intersection(excerpt_words)
                coverage = len(common) / max(len(claim_words), 1)

                # Do not accept a predicate-only match when the claim's leading
                # subject/topic words are absent from the cited sentence.
                normalized_excerpt_words = {
                    self._normalize_anchor_word(word) for word in excerpt_words
                }
                anchor_matches = claim_anchors.intersection(normalized_excerpt_words)
                if claim_anchors and not anchor_matches:
                    continue

                evidence_has_cue = self._has_contradiction_cue(sentence)
                # Explicit refutation language plus a matching subject anchor can
                # flag a contradiction even when the wording differs substantially.
                if evidence_has_cue and not claim_has_cue and common:
                    conflicting = True
                    continue

                if len(common) < 3 or coverage < 0.35:
                    continue

                # Keep the claim's key action tied to the same subject-bearing
                # sentence. This prevents joining a subject from one sentence
                # to a predicate or conditions found in a neighbouring sentence.
                claim_predicates = self._predicate_words(claim_main_clause)
                evidence_main_clause = self._main_proposition(sentence)
                evidence_predicates = self._predicate_words(evidence_main_clause)
                if claim_predicates and not claim_predicates.issubset(evidence_predicates):
                    continue

                # Negation in a condition (for example, "when demand cannot be met")
                # does not reverse the polarity of the main proposition that follows.
                if claim_negated != self._is_negated(evidence_main_clause):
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
    def _main_proposition(cls, text: str) -> str:
        """Return the main clause, excluding a leading condition from polarity checks."""
        text = text.strip()
        # PDF extraction can attach an all-caps section heading to the first
        # sentence (for example, "GRID ELECTRICITY IMPORT When ...").
        text = re.sub(
            r"^[A-Z][A-Z0-9\s:&/()-]{2,}\s+(?=(?:When|If|Unless|Although|While|Because|Since|Once)\b)",
            "",
            text,
        )
        match = re.search(
            r"\b(?:when|if|unless|although|while|because|since|once|provided that|assuming that)\b",
            text,
            flags=re.IGNORECASE,
        )
        if not match:
            return text

        prefix = text[:match.start()].strip(" ,;:")
        if not prefix or len(cls._content_words(prefix)) <= 2:
            # A leading subordinate clause is normally followed by the main
            # proposition after a comma.
            comma = text.find(",", match.end())
            return text[comma + 1:].strip() if comma >= 0 else text[match.end():].strip()

        # A trailing condition qualifies the proposition before it.
        return prefix

    @classmethod
    def _normalize_anchor_word(cls, word: str) -> str:
        """Lightweight morphology for the small subject-anchor safeguard."""
        word = word.casefold()
        if len(word) > 4 and word.endswith("ies"):
            return word[:-3] + "y"
        if len(word) > 4 and word.endswith("ied"):
            return word[:-3] + "y"
        if len(word) > 4 and word.endswith("ed"):
            stem = word[:-2]
            if stem in cls.PREDICATE_LEMMAS:
                return stem
            if stem + "e" in cls.PREDICATE_LEMMAS:
                return stem + "e"
            return stem
        if len(word) > 5 and word.endswith("ing"):
            stem = word[:-3]
            if len(stem) > 2 and stem[-1] == stem[-2]:
                stem = stem[:-1]
            if stem in cls.PREDICATE_LEMMAS:
                return stem
            if stem + "e" in cls.PREDICATE_LEMMAS:
                return stem + "e"
            return stem
        if len(word) > 3 and word.endswith("s"):
            return word[:-1]
        return word

    @classmethod
    def _anchor_words(cls, text: str) -> set[str]:
        """Use the first few content terms as anchors for the claim's topic/subject."""
        ordered = [
            cls._normalize_anchor_word(word)
            for word in re.findall(r"\b[a-zA-Z]{3,}\b", text.casefold())
            if word not in cls.STOP_WORDS and word not in cls.NEGATION_WORDS
        ]
        return set(ordered[:3])

    @classmethod
    def _predicate_words(cls, text: str) -> set[str]:
        """Return recognized action terms to keep subject/action support sentence-local."""
        return {
            cls._normalize_anchor_word(word)
            for word in re.findall(r"\b[a-zA-Z]{3,}\b", text.casefold())
            if cls._normalize_anchor_word(word) in cls.PREDICATE_LEMMAS
        }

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
