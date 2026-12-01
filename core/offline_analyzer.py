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
from .relevance import clean_evidence_excerpt, is_substantive_evidence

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
        tokens = [
            token.lower()
            for token in re.findall(r"\b[a-zA-Z0-9_]{2,}\b", query)
            if token.lower() not in stop_words
        ]
        if not tokens:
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

            matched = {token for token in tokens if re.search(
                rf"(?<![a-z0-9_]){re.escape(token)}(?![a-z0-9_])",
                normalized
            )}
            if not matched:
                continue
            # Reward distinct query-term coverage more than repeated occurrences.
            coverage = len(matched) / len(set(tokens))
            frequency = sum(normalized.count(token) for token in matched)
            score = coverage * 4.0 + min(frequency, 5) * 0.15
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
                relevance_score=round(min(score / 4.75, 1.0), 2)
            ))
        return evidence_list
