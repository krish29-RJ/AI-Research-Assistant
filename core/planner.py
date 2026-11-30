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

logger = logging.getLogger(__name__)

SYSTEM_PLANNER_PROMPT = """You are an expert academic research strategist.
Your task is to decompose a complex topic into 2 to 4 focused, complementary sub-tasks.
For each sub-task, specify:
1. 'task_id': unique string (e.g. 'task_1', 'task_2')
2. 'goal': clear objective of the step
3. 'tool_name': one of 'search_arxiv', 'search_crossref', or 'extract_pdf'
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
        elif mode == ResearchMode.ANDROID_DEVICE:
            return self._plan_android(topic)
        else:
            return self._plan_online(topic)

    def _plan_online(self, topic: str) -> List[SubTask]:
        prompt = f"Decompose this academic research topic into targeted sub-tasks:\nTopic: {topic}"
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
                    query=item.get("query", topic)
                )
                tasks.append(task)
            if tasks:
                return tasks
        except Exception as e:
            logger.warning(f"Failed to parse LLM planner JSON ({e}). Falling back to algorithmic plan.")

        # Robust heuristic fallback plan
        return [
            SubTask(
                task_id="task_1",
                goal="Discover state-of-the-art preprints and foundations",
                tool_name="search_arxiv",
                query=f"{topic} overview"
            ),
            SubTask(
                task_id="task_2",
                goal="Identify peer-reviewed benchmark studies and DOIs",
                tool_name="search_crossref",
                query=f"{topic} empirical results"
            ),
            SubTask(
                task_id="task_3",
                goal="Retrieve latest breakthrough methodologies",
                tool_name="search_arxiv",
                query=f"{topic} architecture"
            )
        ]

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

    def _plan_android(self, topic: str) -> List[SubTask]:
        return [
            SubTask(
                task_id="android_task_1",
                goal="Dispatch lightweight on-device query via Android bridge",
                tool_name="android_inference",
                query=topic
            )
        ]

    def reformulate_query(self, original_query: str, failure_reason: str) -> str:
        """
        Autonomous query reformulation for retry loops.
        Simplifies queries, strips punctuation, or focuses on core keywords.
        """
        # Remove noisy words
        stop_words = {"the", "a", "an", "in", "on", "of", "and", "or", "for", "with", "how", "what", "is"}
        words = [w for w in original_query.replace("-", " ").split() if w.lower() not in stop_words]
        if len(words) > 3:
            return " ".join(words[:4])
        return original_query.split()[0] if original_query else "machine learning"
