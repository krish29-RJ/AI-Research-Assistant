"""
Mac Offline PDF Analysis Engine.
Integrates directly with Ripunjay's extract_pdf module to provide
offline document ingestion, page indexing, and semantic passage retrieval with exact page citations.
"""

import os
import re
import logging
from typing import List, Dict, Any, Optional
from research_tools.pdf import extract_pdf
from research_tools.models import Document, Chunk, ToolResult
from .schemas import Evidence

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

        doc_id = paper_id or f"local:{os.path.basename(path)}"
        result: ToolResult = extract_pdf(path, paper_id=doc_id)

        if result.status == "error" or not result.document:
            err_msg = "; ".join(e.message for e in result.errors) if result.errors else "Unknown extraction error"
            return {
                "success": False,
                "error": err_msg,
                "chunks_indexed": 0
            }

        doc = result.document
        self.indexed_documents[doc_id] = doc
        self.indexed_chunks.extend(doc.chunks)

        return {
            "success": True,
            "document_id": doc_id,
            "filename": os.path.basename(path),
            "sha256": doc.sha256,
            "page_count": doc.page_count,
            "chunks_indexed": len(doc.chunks),
            "warnings": result.warnings
        }

    def search_offline(self, query: str, top_k: int = 4) -> List[Evidence]:
        """
        Search indexed document chunks for relevant passages using token and substring scoring.
        Returns Evidence objects with exact physical page numbers and page labels.
        """
        if not self.indexed_chunks:
            return []

        tokens = [t.lower() for t in re.findall(r"\b[a-zA-Z0-9_]{2,}\b", query)]
        scored_chunks = []

        for chunk in self.indexed_chunks:
            chunk_text_lower = chunk.text.lower()
            score = 0.0

            for qt in tokens:
                if qt in chunk_text_lower:
                    occurrences = chunk_text_lower.count(qt)
                    score += occurrences * 1.5 + 1.0

            # If any tokens matched or query is a general overview
            if score > 0:
                scored_chunks.append((score, chunk))

        # If no specific token matches, fallback to providing the top introductory chunks
        if not scored_chunks:
            scored_chunks = [(0.5, c) for c in self.indexed_chunks[:top_k]]
        else:
            scored_chunks.sort(key=lambda x: x[0], reverse=True)

        evidence_list: List[Evidence] = []
        for rank, (score, chunk) in enumerate(scored_chunks[:top_k]):
            doc_id = chunk.paper_id
            filename = doc_id.replace("local:", "")
            evidence_list.append(Evidence(
                id=f"offline_ev_{rank+1}_{chunk.page_number}",
                source_title=filename,
                source_type="local_pdf",
                citation=f"{filename}, Page {chunk.page_number} (Label: {chunk.page_label})",
                excerpt=chunk.text[:400] + ("..." if len(chunk.text) > 400 else ""),
                page_number=chunk.page_number,
                page_label=chunk.page_label,
                relevance_score=round(min(score / 5.0, 1.0), 2)
            ))

        return evidence_list
