"""Deterministic topic normalization and academic-source relevance checks.

These checks are conservative retrieval safeguards. They do not prove scientific
quality or peer review; they prevent obviously unrelated results entering reports.
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import Iterable

from research_tools.models import Paper
from research_tools.pdf import extract_pdf


_BOILERPLATE_PATTERNS = (
    r"\ball rights reserved\b",
    r"\bcopyright(?:\s|©|\u00a9)*\d{4}\b",
    r"\bpermission to (?:use|copy|reuse|reproduce|distribute)\b",
    r"\bpermission from\s+(?:ieee|springer|elsevier|wiley|acm)\b",
    r"\bpersonal use(?: of this material)? is permitted\b",
    r"\bfor all other uses\b",
    r"\bcreating new collective works\b",
    r"\breprinting/republishing\b",
    r"\bpersonal use only\b",
    r"\bfor personal use\b",
    r"\bdownloaded from\b.*\b(?:ieee|springer|elsevier|wiley|acm)\b",
    r"\bieee xplore\b.*\bterms of use\b",
    r"\bnot for redistribution\b",
    r"\bunauthorized use\b",
    r"\bthis material is for private use\b",
)


def clean_evidence_excerpt(text: str) -> str:
    """Remove publisher boilerplate without losing sentence boundaries in PDF text."""
    if not isinstance(text, str):
        return ""

    # PDF extractors often insert newlines at visual line wraps. Join those
    # wraps before filtering: otherwise a short final line can be discarded,
    # taking the sentence's period (and its polarity boundary) with it.
    normalized = re.sub(r"(?<=\w)-\s*\n\s*(?=\w)", "", text)
    normalized = " ".join(normalized.split())

    # IEEE-style front matter often places a comma-separated keyword list at
    # the start of a PDF page/chunk ("Keywords— ... I. INTRODUCTION"). It is
    # metadata, not a factual passage. Remove the label/list and section heading
    # while retaining the actual introduction paragraph. If the chunk contains
    # only keyword metadata, fail closed rather than treating the list as prose.
    if re.match(r"^\s*(?:keywords?|index\s+terms?)\s*[-–—:]", normalized, re.IGNORECASE):
        introduction = re.search(
            r"(?<![A-Za-z])(?:(?:\d+(?:\.\d+)*|[ivxlcdm]{1,6})\s*[.)]\s*)?introduction\b[.:]?\s*",
            normalized,
            re.IGNORECASE,
        )
        if introduction is None:
            return ""
        normalized = normalized[introduction.end():].lstrip()

    kept = []
    for index, sentence in enumerate(re.split(r"(?<=[.!?])\s+", normalized)):
        candidate = sentence.strip(" \t-|•")
        if not candidate:
            continue
        # A chunk can begin in the middle of a sentence (for example,
        # "supplies a steady-state output..."). Drop a narrowly recognized
        # verb-led continuation, not every lowercase opening: product names
        # such as "n8n" and other intentionally lowercase names are valid.
        opening_word = re.match(r"([a-z]+)\b", candidate)
        continuation_verbs = {
            "supplies", "provides", "supports", "demonstrates", "shows",
            "indicates", "suggests", "reports", "uses", "includes",
            "contains", "requires", "allows", "enables", "offers",
            "produces", "results", "leads", "causes", "increases",
            "decreases", "improves", "reduces", "represents", "consists",
            "forms", "combines", "depends", "achieves", "compares",
        }
        if index == 0 and opening_word and opening_word.group(1) in continuation_verbs:
            continue
        lowered = candidate.casefold()
        if any(re.search(pattern, lowered) for pattern in _BOILERPLATE_PATTERNS):
            continue
        # Filter short headings/footers only after visual line wraps have
        # been reassembled into complete sentences.
        words = re.findall(r"[A-Za-z]{2,}", candidate)
        if len(words) < 5:
            continue
        kept.append(candidate)
    return " ".join(kept).strip()


def is_substantive_evidence(text: str, *, source_title: str | None = None, minimum_words: int = 5) -> bool:
    """Return whether an excerpt contains enough prose to support a research claim.

    A title, DOI, publisher notice, navigation label, or short search metadata
    record can remain visible as a source, but must not be used as claim evidence.
    """
    cleaned = clean_evidence_excerpt(text)
    words = re.findall(r"\b[A-Za-z][A-Za-z'-]{2,}\b", cleaned)
    if len(words) < minimum_words:
        return False
    if source_title:
        excerpt_terms = re.findall(r"[a-z0-9]+", cleaned.casefold())
        title_terms = re.findall(r"[a-z0-9]+", source_title.casefold())
        if title_terms and len(excerpt_terms) <= max(len(title_terms) + 3, int(len(title_terms) * 1.15)):
            overlap = len(set(excerpt_terms) & set(title_terms)) / max(len(set(title_terms)), 1)
            if overlap >= 0.85:
                return False
    lowered = cleaned.casefold()
    return not any(re.search(pattern, lowered) for pattern in _BOILERPLATE_PATTERNS)


_QUERY_STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "how",
    "in", "into", "is", "it", "of", "on", "or", "the", "this", "to", "what",
    "when", "where", "which", "who", "why", "with", "about", "using",
}
_INTENT_WORDS = {
    "research", "researching", "information", "info", "find", "search",
    "compare", "comparing", "comparison", "summarize", "summary", "explain",
    "identify", "discuss", "describe", "investigate", "study", "studies",
    "paper", "papers", "document", "documents", "uploaded", "academic",
    "online", "sources", "source", "evidence", "citations", "citation",
    "topic", "methods", "method", "benefits", "limitations", "limitation",
    "agreements", "differences", "additional", "findings", "both", "other",
    "related", "relevant", "provide", "give", "overview", "latest",
}
_DOCUMENT_STOP_WORDS = _QUERY_STOP_WORDS | _INTENT_WORDS | {
    "you", "your", "we", "our", "they", "their", "will", "can", "could",
    "should", "would", "may", "might", "also", "than", "then", "there",
    "these", "those", "have", "has", "had", "not", "but", "all", "one",
    "two", "three", "first", "next", "step", "steps", "page", "pages",
    "click", "open", "create", "using", "use", "used", "user", "users",
    "file", "files", "name", "called", "like", "work", "works", "working",
    "computer", "local", "install", "setup", "account", "check", "before",
    "after", "make", "made", "run", "runs", "running", "start", "starts",
    "data", "app", "apps", "api", "tool", "tools", "task", "tasks",
    "system", "systems", "lecture", "beginner", "intermediate",
}
_GENERIC_TOPIC_TERMS = {
    "docker", "container", "email", "volume", "field", "fields", "name",
    "check", "install", "setup", "account", "computer", "page", "pages",
    "user", "users", "step", "steps", "data", "file", "files", "app", "apps",
}


def _normalize_token(token: str) -> str:
    token = token.casefold()
    if len(token) > 5 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 4 and token.endswith("s") and not token.endswith(("ss", "us", "is")):
        return token[:-1]
    return token


_IRREGULAR_STEMS = {
    "photovoltaic": "solar",
    "photovoltaics": "solar",
    "pv": "solar",
    "sunlight": "solar",
    "accumulators": "battery",
    "accumulator": "battery",
    "storing": "stor",
    "storage": "stor",
    "stored": "stor",
    "store": "stor",
    "stores": "stor",
    "efficiency": "efficien",
    "efficient": "efficien",
    "efficiently": "efficien",
    "conversion": "convert",
    "converting": "convert",
    "converted": "convert",
    "converts": "convert",
    "electricity": "electr",
    "electric": "electr",
    "electrical": "electr",
    "generation": "generat",
    "generating": "generat",
    "generate": "generat",
    "generated": "generat",
    "generates": "generat",
    "learning": "learn",
    "learned": "learn",
    "networks": "network",
    "neural": "neural",
    "optimization": "optim",
    "optimize": "optim",
    "optimized": "optim",
    "optimizing": "optim",
    "analysis": "analy",
    "analyze": "analy",
    "analyzed": "analy",
    "analyzing": "analy",
    "classification": "classif",
    "classify": "classif",
    "classified": "classif",
    "prediction": "predict",
    "predicting": "predict",
    "predicted": "predict",
    "predictions": "predict",
    "detection": "detect",
    "detecting": "detect",
    "detected": "detect",
    "performance": "perform",
    "latency": "speed",
    "throughput": "speed",
    "speedup": "speed",
    "faster": "speed",
}

_CONCEPT_SYNONYMS: dict[str, tuple[str, ...]] = {
    "solar": ("photovoltaic", "sunlight"),
    "photovoltaic": ("solar", "sunlight"),
    "battery": ("batteries", "accumulator", "cell"),
    "stor": ("battery", "batteries", "reservoir", "capacitor"),
    "power": ("energy", "electricity"),
    "energy": ("power", "electricity"),
    "electr": ("power", "energy"),
    "convert": ("transform", "harvest"),
    "speed": ("latency", "throughput", "runtime"),
    "error": ("fault", "failure", "bug"),
    "method": ("approach", "technique", "algorithm"),
    "approach": ("method", "technique"),
    "model": ("architecture", "network"),
    "privacy": ("confidential", "private", "encrypted"),
}


def stem_token(token: str) -> str:
    """Lightweight deterministic stemmer for lexical retrieval and verification."""
    word = re.sub(r"[^a-z0-9]", "", token.casefold())
    if not word:
        return ""
    if word in _IRREGULAR_STEMS:
        return _IRREGULAR_STEMS[word]
    if len(word) <= 3:
        return word
    if len(word) > 5 and word.endswith("ies"):
        word = word[:-3] + "y"
    elif len(word) > 4 and word.endswith(("ches", "shes", "xes", "zes")):
        word = word[:-2]
    elif len(word) > 4 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        word = word[:-1]

    for suffix in ("ation", "ition", "ments", "ment", "ness", "able", "ible", "ing", "ed", "ly", "er"):
        if len(word) > len(suffix) + 3 and word.endswith(suffix):
            word = word[: -len(suffix)]
            break
    if word in _IRREGULAR_STEMS:
        return _IRREGULAR_STEMS[word]
    return word


def expand_query_stems(tokens: Iterable[str]) -> tuple[list[str], dict[str, set[str]]]:
    """Return primary stems and related concept stems for offline passage matching."""
    primary: list[str] = []
    synonym_map: dict[str, set[str]] = {}
    for raw in tokens:
        stem = stem_token(raw)
        if not stem or len(stem) < 2:
            continue
        if stem not in primary:
            primary.append(stem)
        synonyms = {stem}
        for key in (raw.casefold(), stem):
            for alt in _CONCEPT_SYNONYMS.get(key, ()):
                alt_stem = stem_token(alt)
                if alt_stem:
                    synonyms.add(alt_stem)
        synonym_map[stem] = synonyms
    return primary, synonym_map


def query_terms(query: str) -> list[str]:
    """Return distinctive, normalized terms from a user research request."""
    if not isinstance(query, str):
        return []
    terms = []
    for raw in re.findall(r"[a-zA-Z][a-zA-Z0-9_-]{1,}", query.casefold()):
        term = _normalize_token(raw)
        if term in _QUERY_STOP_WORDS or term in _INTENT_WORDS or len(term) < 2:
            continue
        if term not in terms:
            terms.append(term)
    return terms


def normalize_search_query(query: str, max_terms: int = 8) -> str:
    """Remove request instructions while preserving the substantive search topic."""
    terms = query_terms(query)
    return " ".join(terms[:max_terms]) if terms else (query.strip()[:200] if isinstance(query, str) else "")


def _extract_front_matter_title_and_abstract(page_texts: list[str]) -> tuple[str, str]:
    """Read the paper title and abstract before considering repeated body text."""
    front_matter = "\n".join(page_texts[:2])
    abstract_match = re.search(r"(?im)^\s*abstract\b\s*[:.]?\s*", front_matter)

    title_region = front_matter[:abstract_match.start()] if abstract_match else front_matter
    title_lines = []
    for line in title_region.splitlines():
        if not line.strip() or re.match(r"^\s*(?:arxiv:|doi:|https?://)", line, re.I):
            continue
        normalized_line = " ".join(line.split())
        # A sentence immediately after a short section heading is body text,
        # not a continuation of the title. Keep genuine wrapped title lines.
        if title_lines and re.search(r"[.!?][\"')\]]?$", normalized_line):
            break
        title_lines.append(normalized_line)
        if len(title_lines) == 2:
            break
    # Limit the title region so author names and affiliations do not become
    # search terms.
    title = " ".join(title_lines)

    abstract = ""
    if abstract_match:
        abstract_region = front_matter[abstract_match.end():]
        abstract = re.split(
            r"(?im)^\s*(?:keywords?\s*:|(?:\d+(?:\.\d+)*\.?\s+)?introduction\b)",
            abstract_region,
            maxsplit=1,
        )[0]
    return title, abstract


def extract_document_topic(pdf_path: str | Path, fallback_query: str = "") -> str:
    """Infer a compact search topic from the document's own extractable PDF text."""
    result = extract_pdf(str(pdf_path))
    if result.status not in ("ok", "partial") or not result.document:
        return normalize_search_query(fallback_query) or fallback_query.strip()

    pages = result.document.pages
    page_texts = [page.text for page in pages[: min(12, len(pages))] if page.text.strip()]
    combined = " ".join(page_texts)
    normalized = combined.casefold()
    tokens = [_normalize_token(t) for t in re.findall(r"[a-zA-Z][a-zA-Z0-9_-]{1,}", normalized)]

    # Recognize the terminology actually used in the document while avoiding
    # product-specific setup vocabulary as the only search topic.
    if "n8n" in normalized and ("workflow" in normalized or "workflows" in normalized) and (
        "automation" in normalized or "automate" in normalized
    ):
        return "workflow automation"

    # Prefer the paper's own title and abstract. Whole-document frequency can
    # otherwise elevate repeated background words ("power", "unit", "that")
    # above the actual research subject.
    front_title, front_abstract = _extract_front_matter_title_and_abstract(page_texts)
    front_topic = normalize_search_query(f"{front_title} {front_abstract}")
    if len(query_terms(front_topic)) >= 2 and (front_title or front_abstract):
        return front_topic

    # Fall back to document-wide term frequency for PDFs without usable
    # title/abstract front matter.
    counts = Counter(
        token for token in tokens
        if token not in _DOCUMENT_STOP_WORDS
        and token not in _GENERIC_TOPIC_TERMS
        and len(token) >= 3
    )
    if not counts:
        return normalize_search_query(fallback_query) or fallback_query.strip()

    # A title/abstract is more informative than repeated instructional wording.
    title_text = " ".join(page_texts[:2]).casefold()
    title_terms = {
        _normalize_token(t)
        for t in re.findall(r"[a-zA-Z][a-zA-Z0-9_-]{1,}", title_text)
    }
    ranked = sorted(
        counts,
        key=lambda term: (counts[term] + (2 if term in title_terms else 0), len(term)),
        reverse=True,
    )
    chosen = ranked[:4]
    return " ".join(chosen) if chosen else normalize_search_query(fallback_query)


def paper_relevance_score(paper: Paper, query: str) -> float:
    """Score topic coverage using paper title and abstract, not author/journal metadata."""
    terms = query_terms(query)
    if not terms:
        return 0.0
    title = " ".join(re.findall(r"[a-zA-Z][a-zA-Z0-9_-]{1,}", paper.title.casefold()))
    abstract = " ".join(re.findall(r"[a-zA-Z][a-zA-Z0-9_-]{1,}", (paper.abstract or "").casefold()))
    title_tokens = {_normalize_token(t) for t in title.split()}
    body_tokens = title_tokens | {
        _normalize_token(t) for t in abstract.split()
    }
    matched = set(terms) & body_tokens
    title_matched = set(terms) & title_tokens
    coverage = len(matched) / len(terms)
    title_coverage = len(title_matched) / len(terms)
    return round(min(1.0, 0.80 * coverage + 0.20 * title_coverage), 3)


def evidence_relevance_score(source_title: str, excerpt: str, query: str) -> float:
    """Score a source passage against a research topic using title and passage text."""
    terms = query_terms(query)
    if not terms:
        return 0.0
    title_tokens = {
        _normalize_token(t)
        for t in re.findall(r"[a-zA-Z][a-zA-Z0-9_-]{1,}", source_title.casefold())
    }
    excerpt_tokens = {
        _normalize_token(t)
        for t in re.findall(r"[a-zA-Z][a-zA-Z0-9_-]{1,}", excerpt.casefold())
    }
    matched = set(terms) & (title_tokens | excerpt_tokens)
    title_matched = set(terms) & title_tokens
    coverage = len(matched) / len(terms)
    title_coverage = len(title_matched) / len(terms)
    return round(min(1.0, 0.80 * coverage + 0.20 * title_coverage), 3)


MIN_SOURCE_RELEVANCE_SCORE = 0.70
MIN_WEB_RELEVANCE_SCORE = 0.35


def rank_relevant_web_results(
    papers: Iterable[Paper], query: str, *, minimum_score: float = MIN_WEB_RELEVANCE_SCORE
) -> tuple[list[tuple[Paper, float]], list[tuple[Paper, float]]]:
    """Filter web snippets against the requested topic with a separate threshold."""
    scored = [(paper, paper_relevance_score(paper, query)) for paper in papers]
    scored.sort(key=lambda item: item[1], reverse=True)
    accepted = [(paper, score) for paper, score in scored if score >= minimum_score]
    rejected = [(paper, score) for paper, score in scored if score < minimum_score]
    return accepted, rejected


def rank_relevant_papers(
    papers: Iterable[Paper], query: str, *, minimum_score: float = MIN_SOURCE_RELEVANCE_SCORE
) -> tuple[list[tuple[Paper, float]], list[tuple[Paper, float]]]:
    """Return accepted and rejected records, sorted by relevance.

    Crossref component records (for example, standalone figures) are not research
    papers and are rejected even when their labels contain the search keywords.
    """
    scored = []
    for paper in papers:
        score = paper_relevance_score(paper, query)
        title_lower = paper.title.casefold().strip()
        doi_lower = (paper.doi or "").casefold()
        component_title = bool(re.match(r"^(?:figure|fig\.?|table|supplementary material|supplemental material)\s*\d*\s*[:.)-]", title_lower))
        component_doi = bool(re.search(r"(?:/fig(?:ure)?[-/]\d|/table[-/]\d|\.s\d+$)", doi_lower))
        if (paper.item_type or "").casefold() == "component" or component_title or component_doi:
            score = 0.0
        scored.append((paper, score))
    scored.sort(key=lambda item: (item[1], bool(item[0].abstract)), reverse=True)
    accepted = [(paper, score) for paper, score in scored if score >= minimum_score]
    rejected = [(paper, score) for paper, score in scored if score < minimum_score]
    return accepted, rejected
