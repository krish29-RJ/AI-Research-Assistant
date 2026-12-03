"""
Mac Offline PDF Analysis Engine.
Integrates directly with Ripunjay's extract_pdf module to provide
offline document ingestion, page indexing, and semantic passage retrieval with exact page citations.
"""

import os
import re
import logging
import hashlib
from typing import List, Dict, Any, Optional
from research_tools.pdf import extract_pdf
from research_tools.models import Document, Chunk, ToolResult
from .schemas import Evidence
from .relevance import (
    clean_evidence_excerpt,
    expand_query_stems,
    is_substantive_evidence,
    query_terms,
    stem_token,
)

logger = logging.getLogger(__name__)


class OfflinePDFAnalyzer:
    """
    Offline PDF Analysis for macOS environment.
    Runs entirely on-device without network access, using Ripunjay's page-level extraction
    to provide verifiable page citations and exact text offsets.
    """
    def __init__(self):
        self.indexed_documents: Dict[str, Document] = {}
        self.indexed_chunks: List[Chunk] = []

    def index_pdf(self, file_path: str, paper_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Parse and index a local PDF file into memory using extract_pdf.
        """
        path = os.path.abspath(os.path.expanduser(file_path))
        if not os.path.exists(path):
            return {
                "success": False,
                "error": f"File not found: {path}",
                "chunks_indexed": 0
            }

        # The extractor's default identity is content-addressed (SHA-256), so
        # two different files with the same filename cannot overwrite each other.
        result: ToolResult = extract_pdf(path, paper_id=paper_id)

        if result.status == "error" or not result.document:
            err_msg = "; ".join(e.message for e in result.errors) if result.errors else "Unknown extraction error"
            return {
                "success": False,
                "error": err_msg,
                "chunks_indexed": 0
            }

        doc = result.document
        doc_id = doc.paper_id
        self.indexed_documents[doc_id] = doc
        # Re-indexing the same document replaces its chunks instead of appending
        # an identical copy to the in-memory index.
        self.indexed_chunks = [
            chunk for chunk in self.indexed_chunks if chunk.paper_id != doc_id
        ]
        self.indexed_chunks.extend(doc.chunks)

        return {
            "success": True,
            "document_id": doc_id,
            "file_path": doc.path,
            "filename": os.path.basename(path),
            "sha256": doc.sha256,
            "page_count": doc.page_count,
            "chunks_indexed": len(doc.chunks),
            "warnings": result.warnings
        }

    def clear(self) -> None:
        """Clear the in-memory index before starting an isolated research run."""
        self.indexed_documents.clear()
        self.indexed_chunks.clear()

    def search_offline(self, query: str, top_k: int = 4) -> List[Evidence]:
        """
        Retrieve relevant passages only. No-match queries return no evidence;
        unrelated introductory chunks are never substituted for relevance.
        """
        if not self.indexed_chunks or not isinstance(query, str) or not query.strip() or top_k < 1:
            return []

        stop_words = {
            "about", "after", "also", "among", "been", "being", "between", "could",
            "does", "from", "into", "more", "most", "over", "such", "than", "that",
            "their", "there", "these", "they", "this", "those", "through", "under",
            "using", "were", "what", "when", "where", "which", "while", "with",
            "would", "your", "the", "and", "for", "are", "was", "has", "have",
            "had", "into", "its", "our", "out", "not", "can", "may"
        }
        raw_tokens = query_terms(query)
        if not raw_tokens:
            raw_tokens = [
                token.lower()
                for token in re.findall(r"\b[a-zA-Z0-9_]{2,}\b", query)
                if token.lower() not in stop_words
            ]
        if not raw_tokens:
            return []

        primary_stems, synonym_map = expand_query_stems(raw_tokens)
        if not primary_stems:
            return []

        scored_chunks = []
        seen_passages = set()
        for chunk in self.indexed_chunks:
            text = clean_evidence_excerpt(re.sub(r"\s+", " ", chunk.text).strip())
            if not is_substantive_evidence(text):
                continue
            normalized = text.casefold()
            identity = (chunk.paper_id, chunk.page_number, normalized)
            if not text or identity in seen_passages:
                continue
            seen_passages.add(identity)

            doc_words = re.findall(r"\b[a-zA-Z0-9_]{2,}\b", normalized)
            doc_word_set = set(doc_words)
            doc_stems = [stem_token(word) for word in doc_words]
            doc_stem_set = set(doc_stems)

            exact_hits = sum(1 for token in raw_tokens if token in doc_word_set)
            stem_hits = 0
            synonym_hits = 0
            frequency = 0

            for stem in primary_stems:
                if stem in doc_stem_set:
                    stem_hits += 1
                    frequency += doc_stems.count(stem)
                else:
                    alts = synonym_map.get(stem, set()) - {stem}
                    matched_alts = alts & doc_stem_set
                    if matched_alts:
                        synonym_hits += 1
                        frequency += sum(doc_stems.count(alt) for alt in matched_alts)

            if stem_hits == 0 and synonym_hits == 0:
                continue

            # Weight exact & stemmed term coverage above synonym expansions.
            coverage = (stem_hits + 0.75 * synonym_hits) / len(primary_stems)
            exact_bonus = (exact_hits / len(raw_tokens)) * 0.5
            freq_bonus = min(frequency, 6) * 0.12
            score = coverage * 4.0 + exact_bonus + freq_bonus
            scored_chunks.append((score, chunk))

        scored_chunks.sort(key=lambda item: (item[0], -item[1].page_number), reverse=True)
        evidence_list: List[Evidence] = []
        for rank, (score, chunk) in enumerate(scored_chunks[:top_k], start=1):
            doc = self.indexed_documents.get(chunk.paper_id)
            filename = os.path.basename(doc.path) if doc else chunk.paper_id
            excerpt = clean_evidence_excerpt(chunk.text.strip())
            excerpt = excerpt[:900] + ("…" if len(excerpt) > 900 else "")
            stable_key = hashlib.sha256(
                f"{chunk.paper_id}:{chunk.chunk_id}".encode("utf-8")
            ).hexdigest()[:16]
            evidence_list.append(Evidence(
                id=f"offline_{stable_key}",
                source_title=filename,
                source_type="local_pdf",
                citation=f"{filename}, Page {chunk.page_number} (Label: {chunk.page_label})",
                excerpt=excerpt,
                page_number=chunk.page_number,
                page_label=chunk.page_label,
                relevance_score=round(min(score / 5.0, 1.0), 2)
            ))
        return evidence_list
