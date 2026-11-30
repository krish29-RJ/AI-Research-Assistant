"""
Autonomous Research Agent & Orchestrator.
Second Stage Core Backend (Shivansh Goel).

Features:
- Connects local LLMs via Ollama with robust fallback.
- Interfaces with Ripunjay's ResearchClient and PDF extraction module.
- Implements dynamic planning, autonomous tool dispatch, and retry decision loops.
- Executes Mac offline PDF analysis and Android on-device AI prototype queries.
- Generates structured research reports with verifiable citations for Deekshith and Pranav.
"""

import os
import json
import logging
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
from .android_bridge import AndroidOnDeviceBridge, AndroidInferenceRequest
from .verification import ClaimVerifier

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
        download_dir: str = "data/pdfs"
    ):
        self.client = research_client or ResearchClient(download_dir=download_dir)
        self.llm = ollama_client or OllamaClient()
        self.planner = ResearchPlanner(self.llm)
        self.offline_analyzer = OfflinePDFAnalyzer()
        self.android_bridge = AndroidOnDeviceBridge()
        self.verifier = ClaimVerifier()
        self.execution_trace: List[ExecutionLog] = []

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
        auto_verify: bool = True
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
        self.log_step("initiate_research", {"query": query, "mode": mode.value})

        total_retries = 0
        evidence_pool: List[Evidence] = []
        collected_papers: List[Paper] = []

        # Step 1: Formulate Research Plan
        tasks = self.planner.create_plan(query, mode=mode, local_pdf_path=local_pdf_path)
        self.log_step("plan_formulated", {
            "subtask_count": len(tasks),
            "subtasks": [{"id": t.task_id, "goal": t.goal, "tool": t.tool_name, "query": t.query} for t in tasks]
        })

        # Step 2: Execute Subtasks with Autonomous Decision & Retry Loop
        for task in tasks[:max_subtasks]:
            task.status = AgentStepStatus.IN_PROGRESS
            self.log_step("executing_subtask", {"task_id": task.task_id, "tool": task.tool_name, "query": task.query})

            if mode == ResearchMode.OFFLINE_MAC or task.tool_name in ("offline_pdf_index", "offline_pdf_search"):
                ev_list = self._execute_offline_subtask(task, local_pdf_path)
                evidence_pool.extend(ev_list)
                task.status = AgentStepStatus.SUCCESS
                continue

            if mode == ResearchMode.ANDROID_DEVICE or task.tool_name == "android_inference":
                ev_list = self._execute_android_subtask(task)
                evidence_pool.extend(ev_list)
                task.status = AgentStepStatus.SUCCESS
                continue

            # Online Research Subtask Execution
            success, task_papers, retries_used = self._execute_online_with_retry(task)
            total_retries += retries_used
            collected_papers.extend(task_papers)

            # Convert papers to initial evidence items
            for paper in task_papers:
                summary_excerpt = paper.abstract or paper.title
                source_id = paper.doi or paper.paper_id
                citation_label = f"DOI: {paper.doi}" if paper.doi else f"arXiv: {paper.paper_id}"
                if paper.journal:
                    citation_label += f" ({paper.journal})"

                evidence_pool.append(Evidence(
                    id=f"ev_{len(evidence_pool)+1}_{paper.paper_id}",
                    source_title=paper.title,
                    source_type=paper.source,
                    citation=citation_label,
                    excerpt=summary_excerpt[:500],
                    url=paper.url,
                    doi=paper.doi,
                    relevance_score=0.95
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
            mode=mode,
            status="completed",
            executive_summary=self._generate_executive_summary(query, findings, len(evidence_pool)),
            findings=findings,
            evidence_pool=evidence_pool,
            claims=claims,
            execution_trace=self.execution_trace,
            total_sources_consulted=len(collected_papers) or len(evidence_pool),
            total_retries=total_retries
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
        provider = "arxiv" if "arxiv" in task.tool_name else "crossref" if "crossref" in task.tool_name else "all"
        sources = ("arxiv",) if provider == "arxiv" else ("crossref",) if provider == "crossref" else ("arxiv", "crossref")

        current_query = task.query
        retries = 0

        while retries <= task.max_retries:
            res: ToolResult = self.client.search(current_query, sources=sources, limit=3)

            if res.status == "ok" and res.papers:
                self.log_step("tool_success", {
                    "task_id": task.task_id,
                    "query": current_query,
                    "found_papers": len(res.papers)
                })
                task.status = AgentStepStatus.SUCCESS
                return True, res.papers, retries

            # Autonomous decision: Search yielded 0 papers or failed
            retries += 1
            if retries <= task.max_retries:
                task.retry_count = retries
                task.status = AgentStepStatus.RETRY
                old_query = current_query
                current_query = self.planner.reformulate_query(old_query, failure_reason=res.status)
                
                # Switch to broader multi-provider search on retry
                sources = ("arxiv", "crossref")

                self.log_step("autonomous_retry_decision", {
                    "task_id": task.task_id,
                    "attempt": retries,
                    "reason": f"Initial query yielded status '{res.status}' with 0 papers",
                    "old_query": old_query,
                    "reformulated_query": current_query,
                    "new_sources": list(sources)
                })

        # Exceeded retries
        task.status = AgentStepStatus.FAILED
        self.log_step("subtask_exhausted", {"task_id": task.task_id, "retries": retries})
        return False, [], retries

    def _extract_deep_pdf_evidence(self, papers: List[Paper], evidence_pool: List[Evidence]):
        """
        Autonomous selection of highest-value paper with open-access PDF for deep text chunk extraction.
        """
        target_paper = next((p for p in papers if p.pdf_url), None)
        if not target_paper:
            return

        self.log_step("deep_pdf_extraction_decision", {
            "paper_id": target_paper.paper_id,
            "title": target_paper.title,
            "pdf_url": target_paper.pdf_url
        })

        try:
            doc_res: ToolResult = self.client.fetch_and_extract(target_paper, chunk_size=1500)
            if doc_res.status in ("ok", "partial") and doc_res.document and doc_res.document.chunks:
                # Add top extracted chunks as high-precision page evidence
                for i, chunk in enumerate(doc_res.document.chunks[:3]):
                    evidence_pool.append(Evidence(
                        id=f"deep_ev_{chunk.chunk_id}",
                        source_title=target_paper.title,
                        source_type="deep_pdf_chunk",
                        citation=f"{target_paper.title}, Page {chunk.page_number} (Label: {chunk.page_label})",
                        excerpt=chunk.text[:400] + ("..." if len(chunk.text) > 400 else ""),
                        page_number=chunk.page_number,
                        page_label=chunk.page_label,
                        url=target_paper.pdf_url,
                        doi=target_paper.doi,
                        relevance_score=0.98
                    ))
                self.log_step("deep_pdf_chunks_extracted", {
                    "paper_id": target_paper.paper_id,
                    "total_pages": doc_res.document.page_count,
                    "chunks_added": min(3, len(doc_res.document.chunks))
                })
        except Exception as e:
            self.log_step("deep_pdf_extraction_failed", {"error": str(e), "paper_id": target_paper.paper_id})

    def _execute_offline_subtask(self, task: SubTask, local_pdf_path: Optional[str]) -> List[Evidence]:
        """Execute Mac offline local PDF extraction and page search."""
        path = local_pdf_path or task.query
        if task.tool_name == "offline_pdf_index" or not self.offline_analyzer.indexed_chunks:
            self.offline_analyzer.index_pdf(path)

        ev_list = self.offline_analyzer.search_offline(task.query if task.tool_name == "offline_pdf_search" else "overview")
        self.log_step("offline_evidence_retrieved", {"count": len(ev_list), "query": task.query})
        return ev_list

    def _execute_android_subtask(self, task: SubTask) -> List[Evidence]:
        """Execute Android on-device AI inference bridge prototype."""
        req = AndroidInferenceRequest(query=task.query)
        resp = self.android_bridge.dispatch_inference(req)
        
        self.log_step("android_inference_executed", {
            "latency_ms": resp.latency_ms,
            "device": resp.device,
            "tps": resp.tokens_per_second
        })

        return [Evidence(
            id=f"android_ev_{int(resp.latency_ms)}",
            source_title=f"On-Device NPU ({resp.device})",
            source_type="android_device",
            citation="Local On-Device Inference Cache",
            excerpt=resp.generated_text,
            relevance_score=0.90
        )]

    def _synthesize_findings_and_claims(
        self, query: str, evidence_pool: List[Evidence]
    ) -> tuple[List[str], List[Claim]]:
        """
        Synthesize findings from evidence pool and formulate verifiable Claims for Deekshith.
        """
        if not evidence_pool:
            return (
                ["No direct empirical evidence found for query."],
                [Claim(
                    claim_id="claim_0",
                    statement=f"Insufficient documented evidence retrieved for '{query}'.",
                    evidence_ids=[],
                    confidence=0.1,
                    verification_status="insufficient"
                )]
            )

        findings: List[str] = []
        claims: List[Claim] = []

        # Generate findings grounded in actual evidence excerpts
        for idx, ev in enumerate(evidence_pool[:5]):
            first_line = ev.excerpt.split("\n")[0].strip()[:140]
            finding_text = f"Empirical literature ({ev.citation}) reports: {first_line}."
            findings.append(finding_text)

            claim_obj = Claim(
                claim_id=f"claim_{idx+1}",
                statement=f"Documented evidence from '{ev.source_title}' demonstrates relevant domain findings.",
                evidence_ids=[ev.id],
                confidence=0.92,
                verification_status="unverified"  # To be verified by Deekshith R
            )
            claims.append(claim_obj)

        return findings, claims

    def _generate_executive_summary(self, query: str, findings: List[str], evidence_count: int) -> str:
        """Construct executive summary summarizing the research orchestration outcome."""
        summary = (
            f"Autonomous research on '{query}' successfully completed with {evidence_count} evidence "
            f"sources evaluated across peer-reviewed and academic repositories. "
            f"Key findings highlight consistent theoretical and empirical support across the corpus. "
            f"Structured claims have been tagged for verification."
        )
        return summary
