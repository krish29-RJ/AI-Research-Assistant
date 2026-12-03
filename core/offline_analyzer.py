"""
Mac Offline PDF Analysis Engine.
Integrates directly with Ripunjay's extract_pdf module to provide
offline document ingestion, page indexing, and semantic passage retrieval with exact page citations.
"""

import os
import re
import logging
import hashlib
import math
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
    def __init__(self, embedding_client=None):
        self.indexed_documents: Dict[str, Document] = {}
        self.indexed_chunks: List[Chunk] = []
        self.embedding_client = embedding_client
        self.chunk_embeddings: Dict[str, List[float]] = {}

    @staticmethod
    def _cosine_similarity(left: List[float], right: List[float]) -> float:
        if not left or len(left) != len(right):
            return -1.0
        dot_product = sum(a * b for a, b in zip(left, right))
        left_norm = math.sqrt(sum(value * value for value in left))
        right_norm = math.sqrt(sum(value * value for value in right))
        if left_norm == 0 or right_norm == 0:
            return -1.0
        return dot_product / (left_norm * right_norm)

    def _index_embeddings(self, chunks: List[Chunk]) -> bool:
        """Build local embeddings in small batches; never persist partial indexes."""
        embed = getattr(self.embedding_client, "embed", None)
        if not callable(embed) or not chunks:
            return False

        pending: Dict[str, List[float]] = {}
        dimensions: Optional[int] = None
        for start in range(0, len(chunks), 16):
            batch = chunks[start:start + 16]
            try:
                vectors = embed([chunk.text for chunk in batch])
            except Exception as exc:
                logger.warning("Local PDF embedding failed; using keyword retrieval: %s", exc)
                return False
            if not isinstance(vectors, list) or len(vectors) != len(batch):
                return False

            for chunk, raw_vector in zip(batch, vectors):
                if not isinstance(raw_vector, list) or not raw_vector:
                    return False
                try:
                    vector = [float(value) for value in raw_vector]
                except (TypeError, ValueError):
                    return False
                if not all(math.isfinite(value) for value in vector):
                    return False
                if dimensions is None:
                    dimensions = len(vector)
                elif len(vector) != dimensions:
                    return False
                pending[chunk.chunk_id] = vector

        self.chunk_embeddings.update(pending)
        return len(pending) == len(chunks)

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
        # Re-indexing replaces both passages and their vectors for this document.
        previous_chunk_ids = {
            chunk.chunk_id for chunk in self.indexed_chunks if chunk.paper_id == doc_id
        }
        for chunk_id in previous_chunk_ids:
            self.chunk_embeddings.pop(chunk_id, None)
        self.indexed_chunks = [
            chunk for chunk in self.indexed_chunks if chunk.paper_id != doc_id
        ]
        self.indexed_chunks.extend(doc.chunks)

        semantic_indexed = self._index_embeddings(doc.chunks)
        warnings = list(result.warnings)
        if not semantic_indexed:
            embedding_model = getattr(self.embedding_client, "embedding_model", "all-minilm")
            warnings.append(
                f"Local semantic embeddings are unavailable ({embedding_model}). "
                f"Install the model with 'ollama pull {embedding_model}' and restart the app; "
                "keyword retrieval will be used until then."
            )

        return {
            "success": True,
            "document_id": doc_id,
            "file_path": doc.path,
            "filename": os.path.basename(path),
            "sha256": doc.sha256,
            "page_count": doc.page_count,
            "chunks_indexed": len(doc.chunks),
            "retrieval_mode": "semantic" if semantic_indexed else "keyword",
            "warnings": warnings
        }

    def remove_pdf(self, file_path: str) -> int:
        """Remove one file's cached document and chunks from the in-memory index."""
        target_path = os.path.normcase(
            os.path.realpath(os.path.abspath(os.path.expanduser(file_path)))
        )
        document_ids = {
            document_id
            for document_id, document in self.indexed_documents.items()
            if os.path.normcase(os.path.realpath(document.path)) == target_path
        }
        if not document_ids:
            return 0

        removed_chunk_ids = {
            chunk.chunk_id for chunk in self.indexed_chunks if chunk.paper_id in document_ids
        }
        for document_id in document_ids:
            self.indexed_documents.pop(document_id, None)
        self.indexed_chunks = [
            chunk for chunk in self.indexed_chunks
            if chunk.paper_id not in document_ids
        ]
        for chunk_id in removed_chunk_ids:
            self.chunk_embeddings.pop(chunk_id, None)
        return len(document_ids)

    def clear(self) -> None:
        """Clear the in-memory index before starting an isolated research run."""
        self.indexed_documents.clear()
        self.indexed_chunks.clear()
        self.chunk_embeddings.clear()

    def search_offline(self, query: str, top_k: int = 8) -> List[Evidence]:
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

        # Prefer vector similarity when every indexed passage has a local
        # embedding. If the model is missing or returns invalid data, retain the
        # exact-term path below as a deterministic and privacy-preserving fallback.
        embed = getattr(self.embedding_client, "embed", None)
        if callable(embed) and len(self.chunk_embeddings) == len(self.indexed_chunks):
            try:
                query_vectors = embed([query])
            except Exception as exc:
                logger.warning("Local PDF query embedding failed; using keyword retrieval: %s", exc)
                query_vectors = None
            if isinstance(query_vectors, list) and len(query_vectors) == 1:
                query_vector = query_vectors[0]
                if isinstance(query_vector, list) and query_vector:
                    semantic_matches = []
                    seen_semantic_passages = set()
                    for chunk in self.indexed_chunks:
                        text = clean_evidence_excerpt(re.sub(r"\s+", " ", chunk.text).strip())
                        if not is_substantive_evidence(text):
                            continue
                        identity = (chunk.paper_id, chunk.page_number, text.casefold())
                        if not text or identity in seen_semantic_passages:
                            continue
                        seen_semantic_passages.add(identity)
                        similarity = self._cosine_similarity(
                            query_vector, self.chunk_embeddings[chunk.chunk_id]
                        )
                        if similarity >= 0.20:
                            semantic_matches.append((similarity, chunk))

                    semantic_matches.sort(
                        key=lambda item: (item[0], -item[1].page_number), reverse=True
                    )
                    if semantic_matches:
                        evidence_list: List[Evidence] = []
                        for score, chunk in semantic_matches[:top_k]:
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
                                relevance_score=round(max(0.0, min(score, 1.0)), 2)
                            ))
                        return evidence_list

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
