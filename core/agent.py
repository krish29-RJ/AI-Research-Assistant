"""
Autonomous Research Agent & Orchestrator.
Second Stage Core Backend (Shivansh Goel).

Features:
- Connects local LLMs via Ollama with robust fallback.
- Interfaces with Ripunjay's ResearchClient and PDF extraction module.
- Implements dynamic planning, autonomous tool dispatch, and retry decision loops.
- Executes local PDF analysis and document-grounded Hybrid literature searches.
- Generates structured research reports with verifiable citations for Deekshith and Pranav.
"""

import os
import json
import logging
import re
from typing import List, Dict, Any, Optional
from research_tools.client import ResearchClient
from research_tools.models import Paper, ToolResult, Document

from .schemas import (
    ResearchMode,
    ResearchReport,
    SubTask,
    Evidence,
    Claim,
    ExecutionLog,
    AgentStepStatus,
)
from .ollama_client import OllamaClient
from .planner import ResearchPlanner
from .offline_analyzer import OfflinePDFAnalyzer
from .translator import EnglishTranslator
from .verification import ClaimVerifier
from .relevance import (
    clean_evidence_excerpt, evidence_relevance_score, is_substantive_evidence,
    rank_relevant_papers, rank_relevant_web_results, normalize_search_query,
)

logger = logging.getLogger(__name__)


class AutonomousResearchAgent:
    """
    Autonomous AI Research Agent capable of multi-step planning, tool selection,
    autonomous error recovery & retry loops, offline Mac PDF analysis,
    and structured claim generation.
    """

    def __init__(
        self,
        research_client: Optional[ResearchClient] = None,
        ollama_client: Optional[OllamaClient] = None,
        download_dir: Optional[str] = None
    ):
        self.client = research_client or ResearchClient(download_dir=download_dir)
        self.llm = ollama_client or OllamaClient()
        self.planner = ResearchPlanner(self.llm)
        self.offline_analyzer = OfflinePDFAnalyzer(embedding_client=self.llm)
        self.translator = EnglishTranslator(self.llm)
        self.verifier = ClaimVerifier()
        self.execution_trace: List[ExecutionLog] = []
        self._paper_relevance_scores: Dict[str, float] = {}
        self._provider_notices: List[str] = []
        self.research_topic: str = ""
        self._active_mode = ResearchMode.ONLINE

    @staticmethod
    def format_provider_error(source: str, code: str, message: str = "") -> str:
        """Translate technical provider errors into user-readable diagnostics."""
        src = (source or "").lower()
        err_code = (code or "").lower()
        if src == "searxng" or (src == "web" and err_code == "network_error"):
            return (
                "Local SearXNG web search is unavailable. Start SearXNG in Device Compatibility "
                "or continue using academic sources (arXiv and Crossref)."
            )
        if err_code == "rate_limited":
            label = {"arxiv": "arXiv", "crossref": "Crossref"}.get(src, src.title() or "Provider")
            return f"{label} temporarily rate-limited requests. Try again shortly."
        if err_code in ("network_error", "upstream_error"):
            label = {"arxiv": "arXiv", "crossref": "Crossref", "ollama": "Ollama"}.get(src, src.title() or "Service")
            return f"Could not reach {label}. Check your internet connection or local service status."
        if err_code == "missing_api_key":
            return "General web search is not configured."
        return message or f"{src.title() or 'Provider'} reported an error ({code})."

    def _add_provider_notice(self, notice: str) -> None:
        cleaned = (notice or "").strip()
        if cleaned and cleaned not in self._provider_notices:
            self._provider_notices.append(cleaned)

    def log_step(self, action: str, details: Dict[str, Any]):
        step_num = len(self.execution_trace) + 1
        log = ExecutionLog(step_number=step_num, action=action, details=details)
        self.execution_trace.append(log)
        logger.info(f"[Step {step_num}] {action}: {json.dumps(details, default=str)}")

    def run(
        self,
        query: str,
        mode: ResearchMode = ResearchMode.ONLINE,
        local_pdf_path: Optional[str] = None,
        max_subtasks: int = 3,
        auto_extract_top_pdf: bool = True,
        auto_verify: bool = True,
        include_web: bool = True,
        model: Optional[str] = None,
        hybrid_external_search_approved: bool = False,
    ) -> ResearchReport:
        """
        Main autonomous execution pipeline:
        1. Query decomposition and research planning
        2. Subtask dispatch with autonomous retry and fallback logic
        3. Deep PDF text extraction on key sources
        4. Structured claim synthesis & evidence linking
        5. Verification of claims against evidence citations (Deekshith R)
        """
        if mode == ResearchMode.HYBRID and hybrid_external_search_approved is not True:
            raise ValueError(
                "Hybrid research requires explicit approval to send search "
                "terms from the research question and, when needed, a short topic "
                "extracted from the PDF to external academic providers "
                "(arXiv and Crossref). Use Offline Mode to keep document-derived "
                "information on this device."
            )

        self.execution_trace = []
        self._paper_relevance_scores = {}
        self._provider_notices = []
        self.research_topic = ""
        self._active_mode = mode
        # Each report is an isolated run. Do not allow evidence from earlier
        # documents or queries to leak into this report.
        self.offline_analyzer.clear()
        self.log_step("initiate_research", {"query": query, "mode": mode.value})
        if mode == ResearchMode.HYBRID:
            self.log_step("hybrid_external_search_approved", {
                "destination_providers": ["arxiv", "crossref"],
                "document_file_or_full_text_shared": False,
                "approval_scope": "this_run_only",
            })

        previous_model = self.llm.model if hasattr(self.llm, "model") else None
        if model and hasattr(self.llm, "model"):
            self.llm.model = model
            if hasattr(self.llm, "_model_available"):
                self.llm._model_available = None

        try:
            return self._run_pipeline(
                query=query,
                mode=mode,
                local_pdf_path=local_pdf_path,
                max_subtasks=max_subtasks,
                auto_extract_top_pdf=auto_extract_top_pdf,
                auto_verify=auto_verify,
                include_web=include_web,
            )
        finally:
            if model and previous_model is not None and hasattr(self.llm, "model"):
                self.llm.model = previous_model
                if hasattr(self.llm, "_model_available"):
                    self.llm._model_available = None

    def _run_pipeline(
        self,
        *,
        query: str,
        mode: ResearchMode,
        local_pdf_path: Optional[str],
        max_subtasks: int,
        auto_extract_top_pdf: bool,
        auto_verify: bool,
        include_web: bool,
    ) -> ResearchReport:
        total_retries = 0
        evidence_pool: List[Evidence] = []
        collected_papers: List[Paper] = []
        seen_web_keys = set()
        seen_academic_dois: Dict[str, Paper] = {}
        seen_academic_titles: Dict[str, Paper] = {}
        seen_academic_ids: Dict[str, Paper] = {}
        self._model_summary: Optional[str] = None

        # Step 1: Formulate Research Plan
        tasks = self.planner.create_plan(
            query, mode=mode, local_pdf_path=local_pdf_path, include_web=include_web
        )
        self.log_step("plan_formulated", {
            "subtask_count": len(tasks),
            "subtasks": [{"id": t.task_id, "goal": t.goal, "tool": t.tool_name, "query": t.query} for t in tasks]
        })
        if mode == ResearchMode.ONLINE:
            self.research_topic = normalize_search_query(query)
        else:
            topic_task = next(
                (task for task in tasks if task.tool_name in ("offline_pdf_search", "search_academic", "search_arxiv", "search_crossref")),
                None,
            )
            self.research_topic = normalize_search_query(topic_task.query) if topic_task else normalize_search_query(query)

        # Step 2: Execute Subtasks with Autonomous Decision & Retry Loop
        for task in tasks[:max_subtasks]:
            task.status = AgentStepStatus.IN_PROGRESS
            self.log_step("executing_subtask", {"task_id": task.task_id, "tool": task.tool_name, "query": task.query})

            if mode == ResearchMode.OFFLINE_MAC or task.tool_name in ("offline_pdf_index", "offline_pdf_search"):
                ev_list = self._execute_offline_subtask(task, local_pdf_path)
                evidence_pool.extend(ev_list)
                if task.tool_name == "offline_pdf_index":
                    task.status = (
                        AgentStepStatus.SUCCESS if self.offline_analyzer.indexed_chunks
                        else AgentStepStatus.FAILED
                    )
                else:
                    task.status = (
                        AgentStepStatus.SUCCESS if ev_list else AgentStepStatus.FAILED
                    )
                continue

            # Online Research Subtask Execution
            success, task_papers, retries_used = self._execute_online_with_retry(task)
            total_retries += retries_used

            # Different subtasks and providers can return the same publication.
            # Keep one copy in evidence and deep-PDF extraction across the run.
            unique_task_papers: List[Paper] = []
            duplicates_skipped = 0
            for paper in task_papers:
                doi = (paper.doi or "").strip().casefold()
                title_key = re.sub(r"\W+", " ", paper.title.casefold()).strip()
                if paper.source == "web":
                    # A web page and a scholarly publication may share a title
                    # but remain distinct sources with separate citations.
                    web_key = paper.url.casefold().rstrip("/") or title_key or paper.paper_id.casefold()
                    if web_key in seen_web_keys:
                        duplicates_skipped += 1
                        continue
                    seen_web_keys.add(web_key)
                    unique_task_papers.append(paper)
                    continue

                existing = seen_academic_dois.get(doi) if doi else None
                if existing is None and title_key:
                    title_match = seen_academic_titles.get(title_key)
                    # Same-title records with two different known DOIs may be
                    # distinct publications (for example, corrected editions).
                    if not (title_match and title_match.doi and doi
                            and title_match.doi.casefold() != doi):
                        existing = title_match
                if existing is None and not doi and not title_key:
                    existing = seen_academic_ids.get(paper.paper_id.casefold())

                if existing is not None:
                    # Keep the first occurrence but enrich it with metadata from
                    # the duplicate, especially when arXiv arrived before DOI data.
                    previous_doi = existing.doi
                    previous_abstract = existing.abstract
                    for field in ("doi", "abstract", "pdf_url", "journal", "published", "item_type"):
                        if not getattr(existing, field) and getattr(paper, field):
                            setattr(existing, field, getattr(paper, field))
                    if not existing.authors and paper.authors:
                        existing.authors = list(paper.authors)

                    # The first evidence row may already have been created for
                    # this paper during an earlier task. Keep that row in sync
                    # with any newly recovered DOI or abstract metadata.
                    existing_evidence = next(
                        (item for item in evidence_pool if item.id == f"ev_{existing.paper_id}"),
                        None,
                    )
                    if existing_evidence is not None:
                        if not previous_doi and existing.doi:
                            existing_evidence.doi = existing.doi
                            existing_evidence.citation = f"DOI: {existing.doi}"
                            if existing.journal:
                                existing_evidence.citation += f" ({existing.journal})"
                        if not previous_abstract and existing.abstract:
                            excerpt = clean_evidence_excerpt(existing.abstract)
                            existing_evidence.excerpt = self.translator.translate_to_english(
                                excerpt, allow_network=True
                            )[:500]
                        if not existing_evidence.publication_type and existing.item_type:
                            existing_evidence.publication_type = existing.item_type
                    duplicates_skipped += 1
                    continue

                unique_task_papers.append(paper)
                if doi:
                    seen_academic_dois.setdefault(doi, paper)
                if title_key:
                    seen_academic_titles.setdefault(title_key, paper)
                if not doi and not title_key:
                    seen_academic_ids.setdefault(paper.paper_id.casefold(), paper)

            if duplicates_skipped:
                self.log_step("duplicate_papers_skipped", {
                    "task_id": task.task_id,
                    "count": duplicates_skipped,
                })

            task_papers = unique_task_papers
            collected_papers.extend(task_papers)

            # Convert papers to initial evidence items
            for paper in task_papers:
                original_title = paper.title
                translated_title = self.translator.translate_to_english(
                    original_title, allow_network=True
                )
                source_text = paper.abstract or paper.title
                summary_excerpt = clean_evidence_excerpt(source_text)
                translated_excerpt = self.translator.translate_to_english(
                    summary_excerpt, allow_network=True
                )
                if paper.source == "web":
                    citation_label = f"Web source: {paper.url}"
                else:
                    if paper.doi:
                        citation_label = f"DOI: {paper.doi}"
                    elif paper.source == "arxiv":
                        arxiv_id = paper.paper_id.removeprefix("arxiv:")
                        citation_label = f"arXiv: {arxiv_id}"
                    else:
                        citation_label = paper.paper_id
                    if paper.journal:
                        citation_label += f" ({paper.journal})"
                if translated_title != original_title:
                    citation_label += f"; Original title: {original_title}"

                evidence_pool.append(Evidence(
                    id=f"ev_{paper.paper_id}",
                    source_title=translated_title,
                    source_type=paper.source,
                    citation=citation_label,
                    excerpt=translated_excerpt[:500],
                    url=paper.url,
                    doi=paper.doi,
                    publication_type=paper.item_type,
                    relevance_score=self._paper_relevance_scores.get(paper.paper_id, 0.0)
                ))

        # Step 3: Deep PDF Text & Chunk Extraction (if enabled and papers available)
        if auto_extract_top_pdf and collected_papers and mode in (ResearchMode.ONLINE, ResearchMode.HYBRID):
            self._extract_deep_pdf_evidence(collected_papers, evidence_pool)

        # Step 4: Synthesize Findings and Formulate Verifiable Claims
        findings, claims = self._synthesize_findings_and_claims(query, evidence_pool)

        # Step 5: Log completion and construct Final Standardized Handover Report
        self.log_step("research_completed", {
            "total_evidence": len(evidence_pool),
            "total_claims": len(claims),
            "total_retries": total_retries
        })

        report = ResearchReport(
            query=query,
            research_topic=self.research_topic or None,
            mode=mode,
            status="completed",
            executive_summary=self._generate_executive_summary(
                query, mode, findings, evidence_pool, claims
            ),
            findings=findings,
            evidence_pool=evidence_pool,
            claims=claims,
            execution_trace=self.execution_trace,
            total_sources_consulted=len(self._unique_source_keys(evidence_pool)),
            total_retries=total_retries,
            provider_notices=list(self._provider_notices),
        )

        if auto_verify:
            report = self.verifier.verify_report(report)

        return report

    def _execute_online_with_retry(self, task: SubTask) -> tuple[bool, List[Paper], int]:
        """
        Autonomous decision and retry process:
        - Evaluates tool result status ('ok', 'partial', 'empty', 'error').
        - On empty or failure, reformulates the search query.
        - Fallbacks to alternate providers if specific provider fails.
        - Retries up to task.max_retries.
        """
        tool_name = task.tool_name.casefold()
        provider = (
            "web" if "web" in tool_name or "tavily" in tool_name
            else "arxiv" if "arxiv" in tool_name
            else "crossref" if "crossref" in tool_name
            else "all"
        )
        sources = (
            ("web",) if provider == "web"
            else ("arxiv",) if provider == "arxiv"
            else ("crossref",) if provider == "crossref"
            else ("arxiv", "crossref")
        )
        if provider == "web" and not getattr(self.client, "web_search_enabled", True):
            provider = "all"
            sources = ("arxiv", "crossref")
            self.log_step("web_search_disabled_fallback", {
                "task_id": task.task_id,
                "fallback_sources": list(sources),
                "message": "General web search is disabled; this task will use academic sources instead.",
            })

        current_query = task.query
        retries = 0
        skip_arxiv_after_temporary_failure = False

        while retries <= task.max_retries:
            res: ToolResult = self.client.search(current_query, sources=sources, limit=3)

            for err in res.errors:
                self._add_provider_notice(self.format_provider_error(err.source or provider, err.code, err.message))

            no_relevant_hits = False
            # Provider records are not evidence until their title/snippet matches the topic.
            if res.papers:
                # Translate copies for relevance scoring; keep original provider
                # objects intact so source metadata and original titles survive.
                originals_by_id = {paper.paper_id: paper for paper in res.papers}
                scoring_papers = [
                    self.translator.translate_paper(paper, allow_network=True)
                    for paper in res.papers
                ]
                if provider == "web":
                    accepted, rejected = rank_relevant_web_results(
                        scoring_papers, self.research_topic or current_query
                    )
                    relevance_threshold = 0.35
                else:
                    accepted, rejected = rank_relevant_papers(
                        scoring_papers, self.research_topic or current_query
                    )
                    relevance_threshold = 0.70
                self.log_step("search_results_filtered", {
                    "task_id": task.task_id,
                    "query": current_query,
                    "retrieved": len(res.papers),
                    "accepted": len(accepted),
                    "rejected": len(rejected),
                    "source_type": provider,
                    "minimum_relevance_score": relevance_threshold,
                    "rejected_examples": [
                        {"title": paper.title, "score": score}
                        for paper, score in rejected[:5]
                    ],
                })
                if accepted:
                    relevant_papers = [
                        originals_by_id.get(paper.paper_id, paper) for paper, _score in accepted
                    ]
                    for paper, score in accepted:
                        self._paper_relevance_scores[paper.paper_id] = score
                    self.log_step("tool_success" if res.status == "ok" else "tool_partial_success", {
                        "task_id": task.task_id,
                        "query": current_query,
                        "status": res.status,
                        "found_papers": len(relevant_papers),
                        "provider_errors": [error.code for error in res.errors],
                    })
                    task.status = AgentStepStatus.SUCCESS
                    return True, relevant_papers, retries

                no_relevant_hits = True
                if retries >= task.max_retries:
                    task.status = AgentStepStatus.FAILED
                    self.log_step("no_relevant_sources", {
                        "task_id": task.task_id,
                        "query": current_query,
                        "provider_results": len(res.papers),
                        "message": "Search providers returned records, but none met the relevance threshold.",
                    })
                    return False, [], retries

            # A temporary arXiv refusal must not trigger another reformulated
            # query to the same provider. For combined academic searches, keep
            # the current query and continue with Crossref only.
            arxiv_temporary_error = next(
                (error for error in res.errors
                 if error.source == "arxiv" and error.retryable),
                None,
            )
            if arxiv_temporary_error and "arxiv" in sources:
                remaining_sources = tuple(source for source in sources if source != "arxiv")
                if remaining_sources:
                    sources = remaining_sources
                    skip_arxiv_after_temporary_failure = True
                    self.log_step("provider_temporarily_unavailable", {
                        "task_id": task.task_id,
                        "provider": "arxiv",
                        "code": arxiv_temporary_error.code,
                        "message": "arXiv temporarily refused the request; continuing with other providers without repeating the arXiv query.",
                        "fallback_sources": list(sources),
                    })
                    continue
                task.status = AgentStepStatus.FAILED
                self.log_step("provider_unavailable", {
                    "task_id": task.task_id,
                    "provider": "arxiv",
                    "code": arxiv_temporary_error.code,
                    "message": arxiv_temporary_error.message,
                })
                return False, [], retries

            # Credential and account-limit failures are configuration issues,
            # not search failures; do not spend retries on them.
            fatal_error = next(
                (error for error in res.errors
                 if error.code in ("missing_api_key", "invalid_api_key", "usage_limit", "invalid_request", "rate_limited")
                 or (provider == "web" and error.source == "searxng" and error.code == "network_error")),
                None,
            )
            if fatal_error and not no_relevant_hits:
                task.status = AgentStepStatus.FAILED
                self.log_step("provider_unavailable", {
                    "task_id": task.task_id,
                    "provider": provider,
                    "code": fatal_error.code,
                    "message": fatal_error.message,
                })
                return False, [], retries

            # Autonomous decision: Search yielded 0 papers, irrelevant results, or transient failure
            retries += 1
            if retries <= task.max_retries:
                task.retry_count = retries
                task.status = AgentStepStatus.RETRY
                old_query = current_query
                failure_reason = "irrelevant_results" if no_relevant_hits else res.status
                current_query = self.planner.reformulate_query(
                    old_query,
                    failure_reason=failure_reason,
                    research_topic=self.research_topic,
                    attempt=retries,
                )

                # Keep a web retry on the local SearXNG provider; academic
                # retries broaden only across scholarly providers.
                if provider == "web":
                    sources = ("web",)
                else:
                    sources = ("crossref",) if skip_arxiv_after_temporary_failure else ("arxiv", "crossref")

                self.log_step("autonomous_retry_decision", {
                    "task_id": task.task_id,
                    "attempt": retries,
                    "reason": (
                        f"Initial query returned {len(res.papers)} paper(s), but none met the relevance threshold"
                        if no_relevant_hits
                        else f"Initial query yielded status '{res.status}' with 0 papers"
                    ),
                    "old_query": old_query,
                    "reformulated_query": current_query,
                    "new_sources": list(sources)
                })

        # Exceeded retries
        task.status = AgentStepStatus.FAILED
        self.log_step("subtask_exhausted", {"task_id": task.task_id, "retries": retries})
        return False, [], retries

    @staticmethod
    def research_topic_from_paper(paper: Paper) -> str:
        return normalize_search_query(paper.title) or paper.title

    def _extract_deep_pdf_evidence(self, papers: List[Paper], evidence_pool: List[Evidence]):
        """Extract evidence from up to three ranked open PDFs, skipping irrelevant documents."""
        ranked_papers = sorted(
            papers,
            key=lambda paper: self._paper_relevance_scores.get(paper.paper_id, 0.0),
            reverse=True,
        )
        candidates = [paper for paper in ranked_papers if paper.pdf_url][:3]
        for target_paper in candidates:
            self.log_step("deep_pdf_extraction_decision", {
                "paper_id": target_paper.paper_id,
                "title": target_paper.title,
                "pdf_url": target_paper.pdf_url,
            })
            try:
                doc_res: ToolResult = self.client.fetch_and_extract(target_paper, chunk_size=1500)
                if not (doc_res.status in ("ok", "partial") and doc_res.document and doc_res.document.chunks):
                    self.log_step("deep_pdf_extraction_failed", {
                        "error": "; ".join(error.message for error in doc_res.errors) or doc_res.status,
                        "paper_id": target_paper.paper_id,
                    })
                    continue

                topic = self.research_topic or self.research_topic_from_paper(target_paper)
                ranked_chunks = []
                for chunk in doc_res.document.chunks:
                    excerpt = clean_evidence_excerpt(chunk.text)
                    if not is_substantive_evidence(excerpt, source_title=target_paper.title):
                        continue
                    score = evidence_relevance_score(target_paper.title, excerpt, topic)
                    if score < 0.25:
                        continue
                    ranked_chunks.append((score, chunk, excerpt))
                ranked_chunks.sort(key=lambda item: (item[0], len(item[2])), reverse=True)

                selected = []
                selected_pages = set()
                for item in ranked_chunks:
                    if item[1].page_number in selected_pages:
                        continue
                    selected.append(item)
                    selected_pages.add(item[1].page_number)
                    if len(selected) == 3:
                        break

                if not selected:
                    self.log_step("deep_pdf_extraction_failed", {
                        "error": "PDF contained no substantive topic-relevant passages; trying the next candidate.",
                        "paper_id": target_paper.paper_id,
                        "candidate_chunks": len(ranked_chunks),
                        "chunks_added": 0,
                    })
                    continue

                translated_title = self.translator.translate_to_english(
                    target_paper.title, allow_network=True
                )
                for score, chunk, excerpt in selected:
                    translated_excerpt = self.translator.translate_to_english(
                        excerpt, allow_network=True
                    )
                    evidence_pool.append(Evidence(
                        id=f"deep_ev_{chunk.chunk_id}",
                        source_title=translated_title,
                        source_type="deep_pdf_chunk",
                        citation=f"{target_paper.title}, Page {chunk.page_number} (Label: {chunk.page_label})",
                        excerpt=translated_excerpt[:900] + ("…" if len(translated_excerpt) > 900 else ""),
                        page_number=chunk.page_number,
                        page_label=chunk.page_label,
                        url=target_paper.pdf_url,
                        doi=target_paper.doi,
                        publication_type=target_paper.item_type,
                        relevance_score=score,
                    ))
                self.log_step("deep_pdf_chunks_extracted", {
                    "paper_id": target_paper.paper_id,
                    "total_pages": doc_res.document.page_count,
                    "candidate_chunks": len(ranked_chunks),
                    "chunks_added": len(selected),
                    "selection": "substantive topic-relevant passages from distinct pages",
                })
                return
            except Exception as exc:
                self.log_step("deep_pdf_extraction_failed", {
                    "error": str(exc), "paper_id": target_paper.paper_id,
                })

    def _execute_offline_subtask(self, task: SubTask, local_pdf_path: Optional[str]) -> List[Evidence]:
        """Execute Mac offline local PDF extraction and page search."""
        path = local_pdf_path or task.query
        if task.tool_name == "offline_pdf_index":
            result = self.offline_analyzer.index_pdf(path)
            self.log_step("offline_document_indexed", {
                "success": result.get("success", False),
                "document_id": result.get("document_id"),
                "page_count": result.get("page_count", 0),
                "chunks_indexed": result.get("chunks_indexed", 0),
                "retrieval_mode": result.get("retrieval_mode", "keyword"),
                "error": result.get("error"),
            })
            return []

        if not self.offline_analyzer.indexed_chunks:
            self.log_step("offline_search_skipped", {
                "query": task.query,
                "reason": "No local PDF was successfully indexed.",
            })
            return []

        ev_list = self.offline_analyzer.search_offline(task.query)
        for evidence in ev_list:
            self.translator.translate_evidence(evidence, allow_network=False)
        self.log_step("offline_evidence_retrieved", {
            "count": len(ev_list),
            "query": task.query,
            "unique_evidence_ids": len({e.id for e in ev_list}),
        })
        return ev_list

    def _synthesize_findings_and_claims(
        self, query: str, evidence_pool: List[Evidence]
    ) -> tuple[List[str], List[Claim]]:
        """
        Produce extractive, source-linked claims. This intentionally avoids
        inventing conclusions when no grounded model synthesis is available.
        """
        self._model_summary = None
        model_result = self._synthesize_with_local_model(query, evidence_pool)
        if model_result is not None:
            return model_result

        research_evidence = [
            ev for ev in evidence_pool
            if ev.source_type in ("arxiv", "crossref", "deep_pdf_chunk", "local_pdf", "web")
            and is_substantive_evidence(ev.excerpt, source_title=ev.source_title)
        ]
        if not research_evidence:
            return (
                [f"No relevant evidence passages were retrieved for '{query}'."],
                [Claim(
                    claim_id="claim_0",
                    statement=f"Insufficient documented evidence retrieved for '{query}'.",
                    evidence_ids=[],
                    confidence=0.10,
                    verification_status="insufficient",
                )],
            )

        findings: List[str] = []
        claims: List[Claim] = []
        seen_passages = set()
        for ev in research_evidence:
            passage = " ".join(ev.excerpt.split()).strip()
            # Retain one complete sentence where possible; otherwise use a
            # bounded extract. This is an extractive statement, not a new fact.
            import re
            sentence = re.split(r"(?<=[.!?])\s+", passage, maxsplit=1)[0].strip()
            if len(sentence) > 500:
                sentence = sentence[:497].rsplit(" ", 1)[0] + "..."
            passage_key = (ev.source_title.casefold(), sentence.casefold())
            if not sentence or passage_key in seen_passages:
                continue
            seen_passages.add(passage_key)

            findings.append(f"{ev.source_title} ({ev.citation}): {sentence} [{ev.id}]")
            claims.append(Claim(
                claim_id=f"claim_{len(claims) + 1}",
                statement=sentence,
                evidence_ids=[ev.id],
                confidence=0.65,
                verification_status="unverified",
            ))
            if len(claims) >= 5:
                break

        if not claims:
            return (
                [f"No usable text evidence was extracted for '{query}'."],
                [Claim(
                    claim_id="claim_0",
                    statement=f"Insufficient documented evidence retrieved for '{query}'.",
                    evidence_ids=[],
                    confidence=0.10,
                    verification_status="insufficient",
                )],
            )
        return findings, claims

    def _synthesize_with_local_model(
        self, query: str, evidence_pool: List[Evidence]
    ) -> Optional[tuple[List[str], List[Claim]]]:
        """Ask the configured local model for cited synthesis; reject unsupported output."""
        research_evidence = [
            ev for ev in evidence_pool
            if ev.source_type in ("arxiv", "crossref", "deep_pdf_chunk", "local_pdf", "web")
            and is_substantive_evidence(ev.excerpt, source_title=ev.source_title)
        ]
        if not research_evidence or getattr(self.llm, "_is_online", None) is False:
            return None
        try:
            health = self.llm.check_health()
            if not health.get("online") or not health.get("model_available"):
                return None

            # Select a representative set before filling by relevance so a
            # provider returning many snippets cannot crowd out other sources.
            priority = ("local_pdf", "deep_pdf_chunk", "arxiv", "crossref", "web")
            selected_evidence = []
            selected_ids = set()
            ranked_evidence = sorted(
                research_evidence,
                key=lambda item: item.relevance_score,
                reverse=True,
            )
            for source_type in priority:
                candidate = next(
                    (item for item in ranked_evidence
                     if item.source_type == source_type and item.id not in selected_ids),
                    None,
                )
                if candidate is not None:
                    selected_evidence.append(candidate)
                    selected_ids.add(candidate.id)
            for item in ranked_evidence:
                if len(selected_evidence) >= 6:
                    break
                if item.id not in selected_ids:
                    selected_evidence.append(item)
                    selected_ids.add(item.id)

            source_payload = [
                {
                    "evidence_id": ev.id,
                    "source_title": ev.source_title,
                    "source_type": ev.source_type,
                    "publication_type": ev.publication_type,
                    "relevance_score": ev.relevance_score,
                    "citation": ev.citation,
                    "excerpt": clean_evidence_excerpt(ev.excerpt)[:900],
                }
                for ev in selected_evidence[:6]
            ]
            system_prompt = (
                "You are a cautious research assistant. Use only the supplied "
                "evidence excerpts. Do not add outside facts, invented statistics, or "
                "unsupported causal conclusions. Every finding and claim must cite one or "
                "more supplied evidence_id values copied exactly from the input. Never invent "
                "or alter an evidence ID. Claims must be atomic factual statements directly "
                "supported by a cited passage. Prefer one complete sentence copied verbatim "
                "from a single excerpt; preserve its qualifiers, uncertainty, negation, dates, "
                "population, and scope. Do not turn correlation into causation, a limited result "
                "into a universal conclusion, or a possibility into certainty. Do not combine "
                "details from different passages into one claim. If no passage directly supports "
                "a concise claim, return no claim rather than guessing. "
                "Distinguish uploaded local-document evidence, external academic records, and "
                "general web pages. Web excerpts are search-result snippets, not full-page text; "
                "do not infer facts beyond the supplied snippet. A web page or DOI is not proof "
                "that a source is peer reviewed. "
                "For Hybrid mode, compare the uploaded document with external academic sources: "
                "state agreements, differences, benefits, limitations, and additional findings "
                "only when the cited passages support them. Do not claim a complete comparison "
                "if either source class is missing. Crossref DOI registration does not prove "
                "peer review. Return only JSON with keys executive_summary, findings (array of "
                "objects with statement and evidence_ids), and claims (array of objects with "
                "statement and evidence_ids). Each finding must cite only the passages that "
                "directly support it; do not cite all available sources by default."
            )
            system_prompt += (
                " The executive_summary must be a complete standalone abstract, not a conversational reply or a "
                "generic description of the evidence payload. Every factual sentence "
                "must be supported by the supplied excerpts; omit unsupported claims."
            )
            prompt = (
                f"Research question: {query}\n"
                f"Normalized research topic: {self.research_topic}\n"
                f"Mode: {self._active_mode.value}\n"
                f"Evidence excerpts: {json.dumps(source_payload, ensure_ascii=False)}\n"
                "Create a concise evidence-grounded synthesis. Use only the selected excerpts "
                "Write the finished "
                "research report's executive summary as a standalone reader-facing "
                "abstract, not a conversational reply. For Hybrid mode, organize "
                "findings into agreements, differences, benefits/limitations, and additional "
                "findings when evidence supports those categories. Keep each finding concise. "
                "For every finding and claim, return the exact evidence_id values that directly "
                "support that statement. Do not use unrelated sources. Include at most four "
                "findings and four claims."
            )
            raw = self.llm.generate(prompt=prompt, system=system_prompt, json_format=True)
            data = json.loads(raw)
            summary = data.get("executive_summary")
            raw_findings = data.get("findings", [])
            raw_claims = data.get("claims", [])
            valid_ids = {ev.id for ev in selected_evidence}

            if not isinstance(summary, str) or not summary.strip():
                return None
            if not isinstance(raw_findings, list) or not isinstance(raw_claims, list):
                return None

            claims: List[Claim] = []
            findings: List[str] = []
            evidence_map = {ev.id: ev for ev in research_evidence}
            invalid_finding_references = 0
            invalid_claim_references = 0
            unsupported_model_claims = 0
            conflicting_model_claims = 0
            extractive_claims_added = 0
            validated_statements: List[str] = []

            def exact_evidence_refs(raw_refs: Any) -> Optional[List[str]]:
                """Accept references only when every ID was supplied to the model."""
                if not isinstance(raw_refs, list) or not raw_refs:
                    return None
                if any(not isinstance(ref, str) or ref not in valid_ids for ref in raw_refs):
                    return None
                return list(dict.fromkeys(raw_refs))

            # Validate each model-written finding against the supplied passages,
            # just like a claim. Do not display plausible but unsupported prose.
            for finding in raw_findings[:4]:
                if not isinstance(finding, dict) or not isinstance(finding.get("statement"), str):
                    continue
                statement = finding["statement"].strip()
                refs = exact_evidence_refs(finding.get("evidence_ids"))
                if not statement:
                    continue
                if refs is None:
                    invalid_finding_references += 1
                    continue
                finding_check = Claim(
                    claim_id="finding_check",
                    statement=statement,
                    evidence_ids=refs,
                    confidence=0.60,
                    verification_status="unverified",
                )
                checked_finding = self.verifier.verify_single_claim(
                    finding_check, evidence_map, research_topic=self.research_topic
                )
                if checked_finding.verification_status == "verified":
                    findings.append(f"{statement} " + " ".join(f"[{ref}]" for ref in refs))

            for item in raw_claims[:4]:
                if not isinstance(item, dict) or not isinstance(item.get("statement"), str):
                    continue
                statement = item["statement"].strip()
                refs = exact_evidence_refs(item.get("evidence_ids"))
                if not statement:
                    continue
                if refs is None:
                    invalid_claim_references += 1
                    continue
                claim = Claim(
                    claim_id=f"claim_{len(claims) + 1}",
                    statement=statement,
                    evidence_ids=refs,
                    confidence=0.65,
                    verification_status="unverified",
                )
                checked = self.verifier.verify_single_claim(claim, evidence_map, research_topic=self.research_topic)
                if checked.verification_status == "verified":
                    claims.append(checked)
                    validated_statements.append(checked.statement)
                elif checked.verification_status == "conflicting":
                    # Preserve explicit contradictions for transparent reporting,
                    # but do not treat them as supported claims.
                    claims.append(checked)
                    conflicting_model_claims += 1
                    validated_statements.append(checked.statement)
                else:
                    unsupported_model_claims += 1

            # If the model produced no claim that passed verification, recover
            # only complete sentences copied from the exact supplied evidence.
            # Each fallback is independently checked against its own source.
            if not any(claim.verification_status == "verified" for claim in claims):
                seen_claim_statements = {
                    claim.statement.casefold().strip() for claim in claims
                }
                for evidence in selected_evidence:
                    for sentence in self.verifier._sentences(
                        clean_evidence_excerpt(evidence.excerpt)
                    ):
                        statement = " ".join(sentence.split()).strip()
                        if not statement or len(statement) > 500:
                            continue
                        statement_key = statement.casefold()
                        if statement_key in seen_claim_statements:
                            continue
                        candidate = Claim(
                            claim_id=f"claim_{len(claims) + 1}",
                            statement=statement,
                            evidence_ids=[evidence.id],
                            confidence=0.65,
                            verification_status="unverified",
                        )
                        checked_extract = self.verifier.verify_single_claim(
                            candidate,
                            {evidence.id: evidence},
                            research_topic=self.research_topic,
                        )
                        if checked_extract.verification_status != "verified":
                            continue
                        claims.append(checked_extract)
                        validated_statements.append(checked_extract.statement)
                        seen_claim_statements.add(statement_key)
                        extractive_claims_added += 1
                        break
                    if extractive_claims_added >= 4:
                        break

            if not claims:
                return None

            # Keep only complete model-summary sentences whose proposition is
            # supported by at least one individual supplied evidence passage.
            # Allow a small source-attribution preamble, but verify its core claim.
            supported_summary_sentences = []
            attribution_prefix = re.compile(
                r"^(?:the supplied (?:pdf|document|paper) states that|"
                r"the (?:pdf|document|paper) states that)\s+",
                re.IGNORECASE,
            )
            for sentence in self.verifier._sentences(summary.strip()):
                sentence = " ".join(sentence.split()).strip()
                proposition = attribution_prefix.sub("", sentence).strip()
                if len(self.verifier._content_words(proposition)) < 4:
                    continue
                for evidence in selected_evidence:
                    summary_check = Claim(
                        claim_id="executive_summary_check",
                        statement=proposition,
                        evidence_ids=[evidence.id],
                        confidence=0.50,
                        verification_status="unverified",
                    )
                    checked_summary = self.verifier.verify_single_claim(
                        summary_check,
                        {evidence.id: evidence},
                        research_topic=self.research_topic,
                    )
                    if checked_summary.verification_status == "verified":
                        supported_summary_sentences.append(sentence)
                        break
            self._model_summary = " ".join(supported_summary_sentences).strip() or None

            # A verified extractive fallback must be shown before any explicitly
            # conflicting model claim, so the useful supported result is visible.
            claims.sort(key=lambda item: item.verification_status != "verified")
            self.log_step("local_model_synthesis", {
                "model": health.get("active_model"),
                "findings": len(findings),
                "claims_accepted": len(claims),
                "model_claims_rejected_invalid_references": invalid_claim_references,
                "model_claims_rejected_unsupported": unsupported_model_claims,
                "model_claims_conflicting": conflicting_model_claims,
                "findings_rejected_invalid_references": invalid_finding_references,
                "extractive_claims_added": extractive_claims_added,
                "evidence_considered": len(source_payload),
            })
            return findings or [claim.statement for claim in claims], claims
        except Exception as exc:
            logger.warning("Local model synthesis unavailable; using extractive fallback: %s", exc)
            return None

    @staticmethod
    def _unique_source_keys(evidence_pool: List[Evidence]) -> set[tuple[str, str]]:
        """Count each local document/publication once across all evidence passages."""
        keys: set[tuple[str, str]] = set()
        for evidence in evidence_pool:
            if evidence.source_type not in ("arxiv", "crossref", "deep_pdf_chunk", "local_pdf", "web"):
                continue
            if evidence.source_type == "local_pdf":
                keys.add(("local_pdf", evidence.source_title.casefold().strip()))
            elif evidence.source_type == "web":
                keys.add(("web", (evidence.url or evidence.source_title).casefold().strip().rstrip("/")))
            elif evidence.doi:
                keys.add(("academic", evidence.doi.casefold().strip()))
            else:
                keys.add(("academic", evidence.source_title.casefold().strip()))
        return keys

    def _is_summary_metadata_sentence(
        self, sentence: str, source_title: str = ""
    ) -> bool:
        """Reject paper-title/author-affiliation lines from narrative summaries."""
        sentence_words = re.findall(r"[a-z0-9]+", sentence.casefold())
        title_words = re.findall(r"[a-z0-9]+", (source_title or "").casefold())
        affiliation_terms = {
            "department", "university", "institute", "faculty", "laboratory",
            "laboratories", "college", "school", "affiliation", "corresponding",
            "author", "authors", "email", "orcid", "campus", "postal", "address",
        }
        predicate_lemmas = set(self.verifier.PREDICATE_LEMMAS) | {
            "analyse", "analyze", "balance", "conduct", "coordinate", "develop",
            "evaluate", "examine", "implement", "introduce", "investigate",
            "optimize", "optimise", "propose", "study",
        }

        def contains_predicate(words: list[str]) -> bool:
            for word in words:
                candidates = {word}
                if word.endswith("ing") and len(word) > 5:
                    candidates.update((word[:-3], word[:-3] + "e"))
                if word.endswith("ed") and len(word) > 4:
                    candidates.update((word[:-2], word[:-1]))
                if word.endswith("es") and len(word) > 4:
                    candidates.update((word[:-2], word[:-1]))
                if word.endswith("s") and len(word) > 3:
                    candidates.add(word[:-1])
                if candidates.intersection(predicate_lemmas):
                    return True
            return False

        # Scholarly records sometimes concatenate a paper title and author list
        # into one PDF sentence. Detect a title prefix followed by affiliation
        # details or a short name list, while preserving title-led propositions.
        if len(title_words) >= 4 and sentence_words[:len(title_words)] == title_words:
            trailing_words = sentence_words[len(title_words):]
            if not trailing_words or affiliation_terms.intersection(trailing_words):
                return True
            if len(trailing_words) <= 8 and not contains_predicate(trailing_words):
                return True

        # Uploaded PDFs use the filename as source_title, so the embedded paper
        # title may be unknown. A long title-case line followed by author names
        # is metadata even when the PDF omitted an explicit affiliation label.
        surface_words = re.findall(r"[A-Za-z][A-Za-z'-]*", sentence)
        title_glue_words = {
            "a", "an", "and", "as", "at", "but", "by", "for", "from",
            "in", "into", "nor", "of", "on", "or", "over", "the",
            "to", "under", "with",
        }
        title_content_words = [
            word for word in surface_words if word.casefold() not in title_glue_words
        ]
        title_case_count = sum(word[0].isupper() for word in title_content_words)
        looks_like_title_and_author_line = (
            len(title_content_words) >= 7
            and title_case_count >= 6
            and title_case_count / len(title_content_words) >= 0.70
        )
        if looks_like_title_and_author_line and not contains_predicate(sentence_words):
            return True

        # An affiliation-only line has no research action; preserve sentences
        # that contain a recognizable proposition verb.
        return bool(
            affiliation_terms.intersection(sentence_words)
            and not contains_predicate(sentence_words)
        )

    def _expand_executive_summary(
        self,
        summary: str,
        substantive_evidence: List[Evidence],
    ) -> str:
        """Build a medium-length abstract using only retrieved evidence and scope."""
        summary = re.sub(r"\s+", " ", summary).strip()
        word_count = len(re.findall(r"\b[\w'-]+\b", summary))

        # A short model abstract can be expanded with complete sentences copied
        # from other retrieved passages. Never use truncated snippets or add facts.
        if word_count < 70:
            summary_terms = self.verifier._content_words(summary)
            added_sentences = 0
            for evidence in substantive_evidence:
                for sentence in self.verifier._sentences(clean_evidence_excerpt(evidence.excerpt)):
                    sentence = " ".join(sentence.split()).strip()
                    sentence_terms = self.verifier._content_words(sentence)
                    if (
                        len(sentence_terms) < 7
                        or not re.search(r"[.!?]$", sentence)
                        or len(sentence) > 280
                        or self._is_summary_metadata_sentence(sentence, evidence.source_title)
                    ):
                        continue
                    overlap = len(summary_terms.intersection(sentence_terms)) / max(len(sentence_terms), 1)
                    if overlap >= 0.60:
                        continue
                    summary += " A separate retrieved passage states: " + sentence
                    summary_terms.update(sentence_terms)
                    word_count = len(re.findall(r"\b[\w'-]+\b", summary))
                    added_sentences += 1
                    if word_count >= 55 or added_sentences >= 2:
                        break
                if word_count >= 55 or added_sentences >= 2:
                    break

        # State the limits of a small evidence set instead of padding the abstract
        # with claims that the retrieved excerpts do not establish.
        word_count = len(re.findall(r"\b[\w'-]+\b", summary))
        if word_count < 70:
            summary += (
                " The evidence set is limited to retrieved passages and should be read as "
                "a bounded account of the retrieved material rather than a comprehensive "
                "assessment of the full topic."
            )
            word_count = len(re.findall(r"\b[\w'-]+\b", summary))
        if word_count < 65:
            summary += " The available excerpts do not support broader conclusions beyond the points stated here."

        return summary

    def _generate_executive_summary(
        self,
        query: str,
        mode: ResearchMode,
        findings: List[str],
        evidence_pool: List[Evidence],
        claims: Optional[List[Claim]] = None,
    ) -> str:
        """Create an evidence-grounded abstract without overstating the run's results."""
        research_sources = self._unique_source_keys(evidence_pool)
        substantive_evidence = [
            ev for ev in evidence_pool
            if ev.source_type in ("arxiv", "crossref", "deep_pdf_chunk", "local_pdf", "web")
            and is_substantive_evidence(ev.excerpt, source_title=ev.source_title)
        ]
        passages = len(substantive_evidence)
        if passages == 0:
            notice_suffix = f" {' '.join(self._provider_notices)}" if self._provider_notices else ""
            return (
                f"No substantive evidence passages were retrieved in "
                f"{mode.value.replace('_', ' ')} mode. This run therefore cannot "
                f"support an evidence-based conclusion.{notice_suffix}"
            )

        local_passages = sum(ev.source_type == "local_pdf" for ev in substantive_evidence)
        academic_passages = sum(
            ev.source_type in ("arxiv", "crossref", "deep_pdf_chunk")
            for ev in substantive_evidence
        )
        local_sources = sum(key[0] == "local_pdf" for key in research_sources)

        if mode == ResearchMode.HYBRID and local_passages and not academic_passages:
            academic_filter_events = [
                step.details
                for step in self.execution_trace
                if getattr(step, "action", None) == "search_results_filtered"
                and isinstance(getattr(step, "details", None), dict)
                and step.details.get("source_type") in ("arxiv", "crossref", "all")
            ]
            academic_records_retrieved = sum(
                max(0, int(details.get("retrieved", 0) or 0))
                for details in academic_filter_events
            )
            academic_records_accepted = sum(
                max(0, int(details.get("accepted", 0) or 0))
                for details in academic_filter_events
            )

            if academic_records_retrieved and not academic_records_accepted:
                online_status = (
                    f"Online academic search returned {academic_records_retrieved} record(s), "
                    "but none passed the relevance filter."
                )
            elif academic_records_accepted:
                online_status = (
                    f"Online academic search accepted {academic_records_accepted} record(s), "
                    "but their available excerpts did not contain substantive research text."
                )
            else:
                online_status = (
                    "No substantive online academic passages were returned by the "
                    "available search providers."
                )

            summary = (
                f"Hybrid research retrieved {local_passages} substantive passage(s) "
                f"from {local_sources} uploaded document(s). {online_status} "
                "The available evidence supports analysis of the uploaded document only; "
                "it does not support an external literature comparison."
            )
            return self._expand_executive_summary(summary, substantive_evidence)

        if self._model_summary:
            # Keep the model summary standalone; the user's raw query may contain
            # instructions or multiple questions and is not necessarily a topic label.
            summary = self._expand_executive_summary(
                self._model_summary, substantive_evidence
            )
            evidence_basis = (
                f" Evidence basis: {passages} substantive passage(s) from "
                f"{len(research_sources)} distinct source(s)."
            )
            return summary + evidence_basis

        model_synthesis_accepted = any(
            getattr(step, "action", None) == "local_model_synthesis"
            for step in self.execution_trace
        )
        if model_synthesis_accepted and findings:
            # Prefer only model findings that passed the report's verification gate.
            verified_points = []
            for finding in findings:
                statement = finding.strip()
                for evidence in substantive_evidence:
                    prefix = f"{evidence.source_title} ({evidence.citation}): "
                    if statement.startswith(prefix):
                        statement = statement[len(prefix):]
                        break
                statement = re.sub(r"\s+\[[^\]]+\]", "", statement).strip()
                if len(self.verifier._content_words(statement)) < 5:
                    continue
                if not re.search(r"[.!?]$", statement):
                    statement += "."
                if statement not in verified_points:
                    verified_points.append(statement)
                if len(verified_points) == 4:
                    break
            if verified_points:
                summary = (
                    "The evidence identifies these principal finding(s): "
                    + " ".join(verified_points)
                    + f" The analysis drew on {passages} substantive passage(s) from "
                    + f"{len(research_sources)} distinct source(s). Only "
                    + f"{len(verified_points)} finding(s) passed the text-and-citation "
                    + "checks, so conclusions are limited to the supported points above."
                )
                return self._expand_executive_summary(summary, substantive_evidence)

        mode_description = {
            ResearchMode.ONLINE: "Online research",
            ResearchMode.OFFLINE_MAC: "Offline analysis of the uploaded PDF",
            ResearchMode.HYBRID: "Hybrid research",
        }[mode]
        substantive_ids = {ev.id for ev in substantive_evidence}
        verified_claim_points = []
        seen_points = set()
        for claim in (claims or []):
            statement = " ".join(claim.statement.split()).strip()
            supported_ids = substantive_ids.intersection(claim.evidence_ids)
            if (
                getattr(claim, "verification_status", "") == "verified"
                and supported_ids
                and statement
                and statement.casefold() not in seen_points
            ):
                seen_points.add(statement.casefold())
                verified_claim_points.append(statement.rstrip(".") + ".")
            if len(verified_claim_points) == 2:
                break

        if verified_claim_points:
            summary = (
                f"Based on {passages} substantive evidence passage(s) across "
                f"{len(research_sources)} distinct source(s) using {mode_description}: "
                + " ".join(verified_claim_points)
            )
            return self._expand_executive_summary(summary, substantive_evidence)

        # Extractive fallback: include only complete, substantive sentences from
        # retrieved passages; headings and truncated table fragments are excluded.
        key_points = []
        for evidence in substantive_evidence:
            passage = clean_evidence_excerpt(evidence.excerpt)
            for sentence in self.verifier._sentences(passage):
                sentence = " ".join(sentence.split()).strip()
                words = self.verifier._content_words(sentence)
                # Page headings, author affiliations, table cells and truncated
                # bullet fragments are not reliable narrative summary material.
                if (
                    len(words) < 5
                    or not re.search(r"[.!?]$", sentence)
                    or self._is_summary_metadata_sentence(sentence, evidence.source_title)
                ):
                    continue
                if len(sentence) > 320:
                    sentence = sentence[:317].rsplit(" ", 1)[0] + "..."
                if sentence.casefold() not in seen_points:
                    seen_points.add(sentence.casefold())
                    key_points.append(sentence)
                if len(key_points) == 3:
                    break
            if len(key_points) == 3:
                break

        summary = (
            f"Based on {passages} substantive evidence passage(s) across "
            f"{len(research_sources)} distinct source(s) using {mode_description}:"
        )
        if key_points:
            summary += " The retrieved evidence states: " + " ".join(key_points)
            summary += " This extractive summary includes only complete sentences from the retrieved passages."
        else:
            summary += (
                " The retrieved passages are primarily headings, tables or incomplete list "
                "fragments, so they are insufficient for a reliable narrative summary. "
                "Review the page-linked findings below or run a more focused query."
            )
        if not model_synthesis_accepted:
            summary += " A validated local-model synthesis was not available for this run."
        else:
            summary += " The model-generated findings did not provide a supported standalone summary."
        return self._expand_executive_summary(summary, substantive_evidence)
