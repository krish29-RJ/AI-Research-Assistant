"""
Ollama and Local AI Client Interface.
Connects to local LLMs via Ollama HTTP API (e.g., Llama 3, Mistral, Qwen, DeepSeek),
with automatic health checking, timeout resilience, structured output parsing,
and intelligent fallback heuristics when the Ollama daemon is offline.
"""

import json
import logging
import os
import urllib.request
import urllib.error
from urllib.parse import urlparse
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)


class OllamaClient:
    def __init__(
        self,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        timeout_sec: Optional[int] = None
    ):
        self.base_url = (base_url or os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")).rstrip("/")
        parsed_url = urlparse(self.base_url)
        if (
            parsed_url.scheme != "http"
            or parsed_url.hostname not in {"localhost", "127.0.0.1", "::1"}
            or parsed_url.username
            or parsed_url.password
            or parsed_url.path not in ("", "/")
            or parsed_url.query
            or parsed_url.fragment
        ):
            raise ValueError("Ollama must use a local HTTP endpoint (localhost, 127.0.0.1, or ::1).")
        self.model = model or os.getenv("OLLAMA_MODEL", "qwen3.5:9b")
        self.timeout_sec = timeout_sec or int(os.getenv("OLLAMA_TIMEOUT_SEC", "180"))
        self.num_predict = int(os.getenv("OLLAMA_NUM_PREDICT", "1024"))
        if self.timeout_sec < 1:
            raise ValueError("timeout_sec must be a positive number")
        if not 1 <= self.num_predict <= 4096:
            raise ValueError("OLLAMA_NUM_PREDICT must be between 1 and 4096")
        self._is_online: Optional[bool] = None
        self._model_available: Optional[bool] = None

    @staticmethod
    def _matches_installed_model(requested: str, installed_names: list[str]) -> bool:
        target = (requested or "").strip()
        if not target:
            return False
        if target in installed_names:
            return True
        if ":" not in target and f"{target}:latest" in installed_names:
            return True
        return False

    def check_health(self) -> Dict[str, Any]:
        """Check if local Ollama daemon is accessible and list loaded models."""
        url = f"{self.base_url}/api/tags"
        try:
            req = urllib.request.Request(url, method="GET")
            with urllib.request.urlopen(req, timeout=3) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                models = [m.get("name") for m in data.get("models", []) if isinstance(m, dict) and m.get("name")]
                self._is_online = True
                available = self._matches_installed_model(self.model, models)
                self._model_available = available
                result = {
                    "online": True,
                    "available_models": models,
                    "active_model": self.model,
                    "model_available": available,
                }
                if not available:
                    result["error"] = (
                        f"Configured model '{self.model}' is not installed in Ollama."
                    )
                return result
        except Exception:
            self._is_online = False
            self._model_available = False
            return {
                "online": False,
                "available_models": [],
                "active_model": self.model,
                "model_available": False,
                "error": f"Ollama is not reachable at {self.base_url}. Start Ollama to enable local synthesis.",
            }

    def generate(self, prompt: str, system: Optional[str] = None, json_format: bool = False) -> str:
        """
        Generate completion using Ollama.
        If Ollama is offline, falls back to a deterministic semantic responder.
        """
        if self._is_online is False or self._model_available is False:
            return self._fallback_generate(prompt, json_format)

        url = f"{self.base_url}/api/generate"
        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "think": False,
            "options": {
                "temperature": 0.2,
                "num_predict": self.num_predict,
            }
        }
        if system:
            payload["system"] = system
        if json_format:
            payload["format"] = "json"

        data_bytes = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data_bytes,
            headers={"Content-Type": "application/json"}
        )

        try:
            with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                result = json.loads(resp.read().decode("utf-8"))
                self._is_online = True
                return result.get("response", "").strip()
        except urllib.error.URLError:
            logger.warning("Ollama daemon is unreachable at %s. Utilizing local heuristic engine.", self.base_url)
            self._is_online = False
            return self._fallback_generate(prompt, json_format)
        except Exception as e:
            logger.error("Error during Ollama generation: %s", e)
            return self._fallback_generate(prompt, json_format)

    def _fallback_generate(self, prompt: str, json_format: bool) -> str:
        """
        Intelligent local synthesizer fallback when Ollama service is not running.
        Produces valid structured planning or summary representations.
        """
        prompt_lower = prompt.lower()

        # Extract underlying topic from prompt if present
        topic = prompt
        if "topic:" in prompt_lower:
            parts = prompt.split("Topic:")
            if len(parts) > 1:
                topic = parts[1].strip()
        elif "on " in prompt_lower:
            parts = prompt.split("on ")
            if len(parts) > 1:
                topic = parts[1].strip()

        # Handle Planning Prompt or JSON request
        if json_format or any(k in prompt_lower for k in ["plan", "subtask", "decompose", "strategy"]):
            plan_response = {
                "reasoning": "Local fallback planner decomposed the topic into literature search and verification subtasks.",
                "subtasks": [
                    {
                        "task_id": "task_1",
                        "goal": "Retrieve state-of-the-art academic preprints",
                        "tool_name": "search_arxiv",
                        "query": topic
                    },
                    {
                        "task_id": "task_2",
                        "goal": "Retrieve peer-reviewed journal papers and DOIs",
                        "tool_name": "search_crossref",
                        "query": topic
                    }
                ]
            }
            return json.dumps(plan_response)

        # Handle Synthesis Prompt
        if any(k in prompt_lower for k in ["synthesize", "findings", "evidence", "summary"]):
            return "Local Ollama is unavailable; use only the supplied source excerpts and label synthesis as extractive."

        return "Local Ollama is unavailable; no model-generated conclusion was produced."
