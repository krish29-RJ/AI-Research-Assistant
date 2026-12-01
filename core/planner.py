"""
Research Planner and Orchestrator.
Decomposes complex user inquiries into targeted sub-tasks, assigns tools,
and formulates executable multi-stage research workflows.
"""

import json
import logging
from typing import List, Dict, Any
from .schemas import SubTask, ResearchMode, AgentStepStatus
from .ollama_client import OllamaClient
from .relevance import normalize_search_query, extract_document_topic

logger = logging.getLogger(__name__)

SYSTEM_PLANNER_PROMPT = """You are an expert research strategist for academic and general-web research.
Your task is to decompose a complex topic into 2 to 4 focused, complementary sub-tasks.
For each sub-task, specify:
1. 'task_id': unique string (e.g. 'task_1', 'task_2')
2. 'goal': clear objective of the step
3. 'tool_name': one of 'search_web', 'search_arxiv', 'search_crossref', 'search_academic', or 'extract_pdf'
4. 'query': optimized search string or target keywords

Return ONLY valid JSON matching this schema:
{
  "reasoning": "brief rationale",
  "subtasks": [
    {
      "task_id": "task_1",
      "goal": "...",
      "tool_name": "search_arxiv",
      "query": "..."
    }
  ]
}
"""

class ResearchPlanner:
    def __init__(self, llm_client: OllamaClient):
        self.llm = llm_client

    def create_plan(self, topic: str, mode: ResearchMode = ResearchMode.ONLINE, local_pdf_path: str = None) -> List[SubTask]:
        """
        Formulate an orchestrated research plan based on topic and operating mode.
        """
        logger.info(f"Creating research plan for topic: '{topic}' in mode: '{mode}'")

        if mode == ResearchMode.OFFLINE_MAC:
            return self._plan_offline(topic, local_pdf_path)
        elif mode == ResearchMode.HYBRID:
            return self._plan_hybrid(topic, local_pdf_path)
        else:
            return self._plan_online(topic)

    def _plan_online(self, topic: str) -> List[SubTask]:
        search_topic = normalize_search_query(topic) or topic.strip()
        prompt = f"Decompose this academic research topic into targeted sub-tasks:\nTopic: {search_topic}"
        raw_res = self.llm.generate(prompt=prompt, system=SYSTEM_PLANNER_PROMPT, json_format=True)

        try:
            data = json.loads(raw_res)
            raw_subtasks = data.get("subtasks", [])
            tasks: List[SubTask] = []
            for idx, item in enumerate(raw_subtasks):
                task = SubTask(
                    task_id=item.get("task_id", f"task_{idx+1}"),
                    goal=item.get("goal", f"Research sub-aspect {idx+1}"),
                    tool_name=item.get("tool_name", "search_arxiv"),
                    query=normalize_search_query(item.get("query", search_topic)) or search_topic
                )
                tasks.append(task)
            if tasks:
                return self._include_general_web_task(tasks, search_topic)
        except Exception as e:
            logger.warning(f"Failed to parse LLM planner JSON ({e}). Falling back to algorithmic plan.")

        # Robust heuristic academic plan, supplemented with general web search.
        fallback_tasks = [
            SubTask(
                task_id="task_1",
                goal="Discover state-of-the-art preprints and foundations",
                tool_name="search_arxiv",
                query=f"{search_topic} overview"
            ),
            SubTask(
                task_id="task_2",
                goal="Identify scholarly records and DOIs",
                tool_name="search_crossref",
                query=f"{search_topic} empirical results"
            ),
            SubTask(
                task_id="task_3",
                goal="Retrieve relevant academic methodologies",
                tool_name="search_arxiv",
                query=f"{search_topic} architecture"
            )
        ]
        return self._include_general_web_task(fallback_tasks, search_topic)

    @staticmethod
    def _include_general_web_task(tasks: List[SubTask], search_topic: str) -> List[SubTask]:
        """Always include one deterministic general-web task before scholarly tasks."""
        academic_tasks = [task for task in tasks if task.tool_name != "search_web"]
        web_task = SubTask(
            task_id="web_search",
            goal="Find relevant public websites, official pages and reliable web sources",
            tool_name="search_web",
            query=search_topic,
        )
        return [web_task, *academic_tasks]

    def _plan_offline(self, topic: str, pdf_path: str = None) -> List[SubTask]:
        target_path = pdf_path or "default_document.pdf"
        return [
            SubTask(
                task_id="offline_task_1",
                goal=f"Extract and index full document structure from {target_path}",
                tool_name="offline_pdf_index",
                query=target_path
            ),
            SubTask(
                task_id="offline_task_2",
                goal=f"Perform semantic page retrieval for query '{topic}'",
                tool_name="offline_pdf_search",
                query=topic
            )
        ]

    def _plan_hybrid(self, topic: str, pdf_path: str = None) -> List[SubTask]:
        """Use the uploaded document to define both local and online research context."""
        target_path = pdf_path or "default_document.pdf"
        document_topic = (
            extract_document_topic(target_path, fallback_query=topic)
            if pdf_path else normalize_search_query(topic)
        )
        document_topic = document_topic or normalize_search_query(topic) or topic.strip()
        return [
            SubTask(
                task_id="hybrid_index_local",
                goal=f"Index local research document {target_path}",
                tool_name="offline_pdf_index",
                query=target_path,
            ),
            SubTask(
                task_id="hybrid_search_local",
                goal=f"Retrieve passages about '{document_topic}' from the uploaded document",
                tool_name="offline_pdf_search",
                query=document_topic,
            ),
            SubTask(
                task_id="hybrid_search_online",
                goal=f"Find academic literature relevant to the uploaded document's topic: {document_topic}",
                # Search both scholarly providers for Hybrid mode, then filter
                # the combined results against the same document-derived topic.
                tool_name="search_academic",
                query=document_topic,
            ),
        ]

    def reformulate_query(self, original_query: str, failure_reason: str) -> str:
        """Conservatively normalize a failed search without dropping entity terms."""
        normalized = normalize_search_query(original_query)
        if not normalized:
            return original_query.strip() or "machine learning"
        terms = normalized.split()
        return " ".join(terms[:5]) if len(terms) > 5 else normalized
