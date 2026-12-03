"""
Ollama and Local AI Client Interface.
Connects to local LLMs via Ollama HTTP API (e.g., Llama 3, Mistral, Qwen, DeepSeek),
with automatic health checking, timeout resilience, structured output parsing,
and intelligent fallback heuristics when the Ollama daemon is offline.
"""

import json
import logging
import math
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
        timeout_sec: Optional[int] = None,
        num_ctx: Optional[int] = None,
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
        self.model = model or os.getenv("OLLAMA_MODEL", "qwen3.5:2b")
        self.timeout_sec = timeout_sec or int(os.getenv("OLLAMA_TIMEOUT_SEC", "180"))
        self.num_predict = int(os.getenv("OLLAMA_NUM_PREDICT", "1024"))
        self.num_ctx = num_ctx if num_ctx is not None else int(os.getenv("OLLAMA_NUM_CTX", "8192"))
        self.embedding_model = os.getenv("OLLAMA_EMBEDDING_MODEL", "all-minilm").strip() or "all-minilm"
        if self._canonical_model_reference(self.embedding_model) is None:
            raise ValueError("OLLAMA_EMBEDDING_MODEL must be a valid local Ollama model reference.")
        self._embedding_model_available: Optional[bool] = None
        if self.timeout_sec < 1:
            raise ValueError("timeout_sec must be a positive number")
        if not 1 <= self.num_predict <= 4096:
            raise ValueError("OLLAMA_NUM_PREDICT must be between 1 and 4096")
        if not 2048 <= self.num_ctx <= 32768:
            raise ValueError("OLLAMA_NUM_CTX must be between 2048 and 32768")
        self._is_online: Optional[bool] = None
        self._model_available: Optional[bool] = None

    @staticmethod
    def _canonical_model_reference(reference: Any) -> Optional[str]:
        """Normalize Ollama's implicit default tag without changing model identity.

        Ollama treats an untagged reference (for example, llama3) as
        llama3:latest. Other tags, namespaces, and quantization variants remain
        distinct: a different size or variant must never satisfy the configured
        model.
        """
        if not isinstance(reference, str):
            return None

        normalized = reference.strip()
        if not normalized or any(character.isspace() for character in normalized):
            return None

        if ":" not in normalized:
            normalized = f"{normalized}:latest"
        else:
            repository, _separator, tag = normalized.rpartition(":")
            if not repository or not tag:
                return None

        return normalized

    @classmethod
    def _model_is_installed(cls, requested_model: str, installed_models: Any) -> bool:
        """Return True only for the requested model reference or its latest alias."""
        requested = cls._canonical_model_reference(requested_model)
        if requested is None or not isinstance(installed_models, list):
            return False

        for entry in installed_models:
            # Ollama's /api/tags schema is a list of objects. Ignore malformed
            # primitive entries instead of treating them as valid model tags.
            if not isinstance(entry, dict):
                continue
            installed_name = entry.get("name")
            if not isinstance(installed_name, str) or not installed_name.strip():
                # Ollama's tag response normally supplies both fields. Accept
                # the model field when name is absent in a response.
                installed_name = entry.get("model")
            if cls._canonical_model_reference(installed_name) == requested:
                return True
        return False


    @classmethod
    def _matches_installed_model(cls, requested: str, installed_names: Any) -> bool:
        """Match API model-name lists without relaxing Ollama tag-response validation."""
        if not isinstance(installed_names, list):
            return False
        normalized_entries = [
            {"name": name} if isinstance(name, str) else name
            for name in installed_names
        ]
        return cls._model_is_installed(requested, normalized_entries)

    def check_health(self) -> Dict[str, Any]:
        """Check whether the configured model is installed in the local Ollama daemon."""
        url = f"{self.base_url}/api/tags"
        try:
            req = urllib.request.Request(url, method="GET")
            with urllib.request.urlopen(req, timeout=3) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                if not isinstance(data, dict):
                    raise ValueError("Ollama returned an invalid model-list response.")
                installed_models = data.get("models", [])
                if not isinstance(installed_models, list):
                    raise ValueError("Ollama returned an invalid model-list response.")

                models = []
                for entry in installed_models:
                    if not isinstance(entry, dict):
                        continue
                    name = entry.get("name")
                    if not isinstance(name, str) or not name.strip():
                        name = entry.get("model")
                    if isinstance(name, str) and name.strip():
                        models.append(name.strip())

                self._is_online = True
                available = self._model_is_installed(self.model, installed_models)
                self._model_available = available
                return {
                    "online": True,
                    "available_models": models,
                    "active_model": self.model,
                    "model_available": available
                }
        except Exception as e:
            self._is_online = False
            self._model_available = False
            return {
                "online": False,
                "available_models": [],
                "active_model": self.model,
                "model_available": False,
                "error": str(e)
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
                "num_ctx": self.num_ctx,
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

    def embed(self, texts: str | list[str]) -> Optional[list[list[float]]]:
        """
        Generate document/query embeddings through the local Ollama daemon.

        The embedding model is never downloaded automatically. When the configured
        model is not installed or the local endpoint fails, return None so callers
        can use their deterministic keyword fallback instead.
        """
        if isinstance(texts, str):
            inputs = [texts]
        elif isinstance(texts, list):
            inputs = texts
        else:
            return None

        if not inputs or any(not isinstance(item, str) or not item.strip() for item in inputs):
            return None
        if self._embedding_model_available is False:
            return None

        try:
            if self._embedding_model_available is None:
                tags_request = urllib.request.Request(f"{self.base_url}/api/tags", method="GET")
                with urllib.request.urlopen(tags_request, timeout=3) as response:
                    tags_data = json.loads(response.read().decode("utf-8"))
                installed_models = tags_data.get("models", []) if isinstance(tags_data, dict) else []
                if not self._model_is_installed(self.embedding_model, installed_models):
                    self._embedding_model_available = False
                    logger.info(
                        "Local embedding model %s is not installed; keyword PDF retrieval will be used.",
                        self.embedding_model,
                    )
                    return None
                self._embedding_model_available = True

            payload = {
                "model": self.embedding_model,
                "input": inputs,
                "truncate": True,
                "keep_alive": "30s",
            }
            request = urllib.request.Request(
                f"{self.base_url}/api/embed",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=min(self.timeout_sec, 60)) as response:
                data = json.loads(response.read().decode("utf-8"))

            raw_embeddings = data.get("embeddings") if isinstance(data, dict) else None
            if not isinstance(raw_embeddings, list) or len(raw_embeddings) != len(inputs):
                raise ValueError("Ollama returned an unexpected embedding count.")

            embeddings: list[list[float]] = []
            dimensions: Optional[int] = None
            for raw_vector in raw_embeddings:
                if not isinstance(raw_vector, list) or not raw_vector:
                    raise ValueError("Ollama returned an empty or invalid embedding.")
                vector = [float(value) for value in raw_vector]
                if not all(math.isfinite(value) for value in vector):
                    raise ValueError("Ollama returned a non-finite embedding value.")
                if dimensions is None:
                    dimensions = len(vector)
                elif len(vector) != dimensions:
                    raise ValueError("Ollama returned embeddings with inconsistent dimensions.")
                embeddings.append(vector)

            self._embedding_model_available = True
            return embeddings
        except Exception as exc:
            self._embedding_model_available = False
            logger.warning(
                "Local embedding retrieval is unavailable (%s); using keyword PDF retrieval.",
                exc,
            )
            return None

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
