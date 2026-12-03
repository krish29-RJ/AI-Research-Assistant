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
        self.offline_analyzer = OfflinePDFAnalyzer()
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
    ) -> ResearchReport:
        """
        Main autonomous execution pipeline:
        1. Query decomposition and research planning
        2. Subtask dispatch with autonomous retry and fallback logic
        3. Deep PDF text extraction on key sources
        4. Structured claim synthesis & evidence linking
        5. Verification of claims against evidence citations (Deekshith R)
        """
        self.execution_trace = []
        self._paper_relevance_scores = {}
        self._provider_notices = []
        self.research_topic = ""
        self._active_mode = mode
        # Each report is an isolated run. Do not allow evidence from earlier
        # documents or queries to leak into this report.
        self.offline_analyzer.clear()
        self.log_step("initiate_research", {"query": query, "mode": mode.value})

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
        seen_paper_keys = set()
        seen_title_dois: Dict[str, Optional[str]] = {}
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
                    # but must remain distinct sources with separate citations.
                    paper_key = f"web-url:{paper.url.casefold().rstrip('/') or title_key}"
                    if paper_key in seen_paper_keys:
                        duplicates_skipped += 1
                        continue
                    seen_paper_keys.add(paper_key)
                else:
                    doi_key = f"doi:{doi}" if doi else None
                    is_dup = bool(doi_key and doi_key in seen_paper_keys)
                    if not is_dup and title_key and title_key in seen_title_dois:
                        existing_doi = seen_title_dois[title_key]
                        if not (existing_doi and doi and existing_doi != doi):
                            is_dup = True
                    if is_dup:
                        duplicates_skipped += 1
                        continue
                    if doi_key:
                        seen_paper_keys.add(doi_key)
                    if title_key:
                        seen_title_dois.setdefault(title_key, doi or None)
                    if not doi_key and not title_key:
                        fallback_key = f"id:{paper.paper_id.casefold()}"
                        if fallback_key in seen_paper_keys:
                            duplicates_skipped += 1
                            continue
                        seen_paper_keys.add(fallback_key)
                unique_task_papers.append(paper)

            if duplicates_skipped:
                self.log_step("duplicate_papers_skipped", {
                    "task_id": task.task_id,
                    "count": duplicates_skipped,
                })

            task_papers = unique_task_papers
            collected_papers.extend(task_papers)

            # Convert papers to initial evidence items
            for paper in task_papers:
                summary_excerpt = clean_evidence_excerpt(paper.abstract or paper.title)
                if paper.source == "web":
                    citation_label = f"Web source: {paper.url}"
                else:
                    citation_label = f"DOI: {paper.doi}" if paper.doi else f"arXiv: {paper.paper_id}"
                    if paper.journal:
                        citation_label += f" ({paper.journal})"

                evidence_pool.append(Evidence(
                    id=f"ev_{paper.paper_id}",
                    source_title=paper.title,
                    source_type=paper.source,
                    citation=citation_label,
                    excerpt=summary_excerpt[:500],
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

        current_query = task.query
        retries = 0

        while retries <= task.max_retries:
            res: ToolResult = self.client.search(current_query, sources=sources, limit=3)

            for err in res.errors:
                self._add_provider_notice(self.format_provider_error(err.source or provider, err.code, err.message))

            no_relevant_hits = False
            # Provider records are not evidence until their title/snippet matches the topic.
            if res.papers:
                for paper in res.papers:
                    self.translator.translate_paper(paper, allow_network=True)
                if provider == "web":
                    accepted, rejected = rank_relevant_web_results(
                        res.papers, self.research_topic or current_query
                    )
                    relevance_threshold = 0.35
                else:
                    accepted, rejected = rank_relevant_papers(
                        res.papers, self.research_topic or current_query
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
                    relevant_papers = [paper for paper, _score in accepted]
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

            # Credential, account-limit, and local SearXNG connection failures
            # are configuration/runtime issues; do not spend retries on them.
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
                sources = ("web",) if provider == "web" else ("arxiv", "crossref")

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
        """
        Autonomous selection of highest-value paper with open-access PDF for deep text chunk extraction.
        """
        ranked_papers = sorted(
            papers,
            key=lambda paper: self._paper_relevance_scores.get(paper.paper_id, 0.0),
            reverse=True,
        )
        candidates = [p for p in ranked_papers if p.pdf_url][:3]
        for target_paper in candidates:
            self.log_step("deep_pdf_extraction_decision", {
                "paper_id": target_paper.paper_id,
                "title": target_paper.title,
                "pdf_url": target_paper.pdf_url
            })

            try:
                doc_res: ToolResult = self.client.fetch_and_extract(target_paper, chunk_size=1500)
                if doc_res.status in ("ok", "partial") and doc_res.document and doc_res.document.chunks:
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

                    # Prefer distinct pages so one long page does not dominate the report.
                    selected = []
                    selected_pages = set()
                    for item in ranked_chunks:
                        if item[1].page_number in selected_pages:
                            continue
                        selected.append(item)
                        selected_pages.add(item[1].page_number)
                        if len(selected) == 3:
                            break
                    for score, chunk, excerpt in selected:
                        translated_excerpt = self.translator.translate_to_english(excerpt, allow_network=True)
                        evidence_pool.append(Evidence(
                            id=f"deep_ev_{chunk.chunk_id}",
                            source_title=target_paper.title,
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
                self.log_step("deep_pdf_extraction_failed", {
                    "error": "; ".join(e.message for e in doc_res.errors) or doc_res.status,
                    "paper_id": target_paper.paper_id,
                })
            except Exception as e:
                self.log_step("deep_pdf_extraction_failed", {"error": str(e), "paper_id": target_paper.paper_id})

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
        allow_net = self._active_mode != ResearchMode.OFFLINE_MAC
        for ev in ev_list:
            self.translator.translate_evidence(ev, allow_network=allow_net)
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
                "more supplied evidence_id values. If the evidence is insufficient, say so. "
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
            prompt = (
                f"Research question: {query}\n"
                f"Normalized research topic: {self.research_topic}\n"
                f"Mode: {self._active_mode.value}\n"
                f"Evidence excerpts: {json.dumps(source_payload, ensure_ascii=False)}\n"
                "Create a concise evidence-grounded synthesis. For Hybrid mode, organize "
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

            # Validate each model-written finding against the supplied passages,
            # just like a claim. Do not display plausible but unsupported prose.
            for finding in raw_findings[:4]:
                if not isinstance(finding, dict) or not isinstance(finding.get("statement"), str):
                    continue
                statement = finding["statement"].strip()
                refs = finding.get("evidence_ids", [])
                if not statement or not isinstance(refs, list):
                    continue
                refs = list(dict.fromkeys(ref for ref in refs if ref in valid_ids))
                if not refs:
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
                refs = item.get("evidence_ids", [])
                if not isinstance(refs, list) or not refs:
                    continue
                refs = list(dict.fromkeys(ref for ref in refs if ref in valid_ids))
                if not refs:
                    continue
                claim = Claim(
                    claim_id=f"claim_{len(claims) + 1}",
                    statement=item["statement"].strip(),
                    evidence_ids=refs,
                    confidence=0.65,
                    verification_status="unverified",
                )
                checked = self.verifier.verify_single_claim(claim, evidence_map, research_topic=self.research_topic)
                if checked.verification_status in ("verified", "conflicting"):
                    claims.append(checked)

            if not claims:
                return None
            self._model_summary = summary.strip()
            self.log_step("local_model_synthesis", {
                "model": health.get("active_model"),
                "findings": len(findings),
                "claims_accepted": len(claims),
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

    def _generate_executive_summary(
        self,
        query: str,
        mode: ResearchMode,
        findings: List[str],
        evidence_pool: List[Evidence],
        claims: Optional[List[Claim]] = None,
    ) -> str:
        """Synthesize a concise, coherent summary strictly from relevant retrieved evidence."""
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
                f"Research for '{query}' ran in {mode.value} mode, but no relevant evidence "
                f"passages were retrieved from the configured sources.{notice_suffix}"
            )

        local_passages = sum(ev.source_type == "local_pdf" for ev in substantive_evidence)
        academic_passages = sum(
            ev.source_type in ("arxiv", "crossref", "deep_pdf_chunk")
            for ev in substantive_evidence
        )
        local_sources = sum(key[0] == "local_pdf" for key in research_sources)
        if mode == ResearchMode.HYBRID and local_passages and not academic_passages:
            return (
                f"Hybrid research for '{query}' retrieved {local_passages} passage(s) from "
                f"{local_sources} uploaded document(s), but no online academic sources met "
                f"the relevance threshold for '{self.research_topic}'. No external literature "
                "comparison is claimed."
            )

        if self._model_summary:
            return f"Local model synthesis ({mode.value}): {self._model_summary.strip()}"

        # Extractive coherent summary: distill top non-redundant evidence sentences
        # rather than appending unrelated boilerplate.
        mode_description = {
            ResearchMode.ONLINE: "online web and academic sources",
            ResearchMode.OFFLINE_MAC: "offline local PDF analysis",
            ResearchMode.HYBRID: "combined local PDF and online academic sources",
        }[mode]

        key_points: List[str] = []
        seen_points = set()
        for claim in (claims or []):
            text = " ".join(claim.statement.split()).strip()
            if text and text.casefold() not in seen_points and claim.evidence_ids:
                seen_points.add(text.casefold())
                key_points.append(text.rstrip(".") + ".")
            if len(key_points) == 2:
                break

        if not key_points:
            for ev in sorted(substantive_evidence, key=lambda item: item.relevance_score, reverse=True):
                first_sentence = re.split(r"(?<=[.!?])\s+", " ".join(ev.excerpt.split()), maxsplit=1)[0].strip()
                if first_sentence and first_sentence.casefold() not in seen_points:
                    seen_points.add(first_sentence.casefold())
                    key_points.append(first_sentence.rstrip(".") + ".")
                if len(key_points) == 2:
                    break

        lead = (
            f"Based on {passages} relevant passage(s) across {len(research_sources)} distinct source(s) "
            f"using {mode_description}:"
        )
        if key_points:
            return f"{lead} {' '.join(key_points)}"
        return f"{lead} findings are linked to their source references."
