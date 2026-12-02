"""Automatic English translation for non-English research metadata and excerpts."""

from __future__ import annotations

import logging
import re
from typing import Dict, Optional

import requests

logger = logging.getLogger(__name__)

_NON_LATIN_RE = re.compile(
    r"[\u0400-\u04FF\u0600-\u06FF\u0900-\u097F\u0E00-\u0E7F\u3040-\u30FF\u4E00-\u9FFF\uAC00-\uD7AF\u0370-\u03FF]"
)

_ENGLISH_MARKERS = {
    "the", "and", "of", "in", "to", "is", "are", "was", "were", "for", "with",
    "that", "this", "from", "by", "on", "as", "an", "we", "which", "using",
    "use", "can", "not", "be", "have", "has", "into", "about", "more",
    "between", "study", "paper", "research", "model", "system", "method",
    "results", "based", "data", "analysis",
}

_NON_ENGLISH_MARKERS = {
    # Indonesian / Malay
    "yang", "dan", "ini", "itu", "untuk", "dalam", "pada", "adalah", "dengan",
    "dari", "ke", "di", "oleh", "sebagai", "penelitian", "menggunakan",
    "bertujuan", "mengetahui", "perkembangan", "pengaruh", "analisis",
    # Spanish / Portuguese / French / Italian / German / Dutch
    "el", "la", "los", "las", "con", "una", "para", "del", "por", "como",
    "não", "com", "uma", "dos", "das", "est", "les", "des", "pour", "dans",
    "sur", "avec", "qui", "que", "der", "die", "das", "und", "ein", "eine",
    "für", "mit", "von", "zu", "auf", "ist", "sind", "che", "per", "della",
    "nel", "van", "het", "een", "met", "voor",
}


def looks_non_english(text: str) -> bool:
    """Return True when text appears to be written in a language other than English."""
    if not isinstance(text, str) or not text.strip():
        return False
    if _NON_LATIN_RE.search(text):
        return True

    words = re.findall(r"[a-zA-ZÀ-ÿ]+", text.casefold())
    if not words:
        return False

    en_hits = sum(1 for word in words if word in _ENGLISH_MARKERS)
    foreign_hits = sum(1 for word in words if word in _NON_ENGLISH_MARKERS)

    if len(words) < 4:
        return foreign_hits >= 1 and en_hits == 0
    if foreign_hits >= 2 and foreign_hits > en_hits:
        return True
    if len(words) >= 6 and en_hits == 0:
        return True
    return False


class EnglishTranslator:
    """Translate non-English titles, abstracts, and excerpts into English."""

    _ENDPOINT = "https://translate.googleapis.com/translate_a/single"

    def __init__(self, llm_client=None, timeout: float = 8.0):
        self.llm = llm_client
        self.timeout = timeout
        self._cache: Dict[str, str] = {}

    def translate_to_english(self, text: str, *, allow_network: bool = True) -> str:
        """Translate text to English if it appears non-English; return original on fallback."""
        if not isinstance(text, str) or not text.strip():
            return text
        if not looks_non_english(text):
            return text
        cached = self._cache.get(text)
        if cached is not None:
            return cached

        translated = self._translate_with_ollama(text)
        if not translated and allow_network:
            translated = self._translate_with_http(text)

        result = translated.strip() if isinstance(translated, str) and translated.strip() else text
        self._cache[text] = result
        return result

    def translate_paper(self, paper, *, allow_network: bool = True):
        """Translate a Paper's title and abstract in-place when non-English."""
        if paper.title:
            paper.title = self.translate_to_english(paper.title, allow_network=allow_network)
        if paper.abstract:
            paper.abstract = self.translate_to_english(paper.abstract, allow_network=allow_network)
        return paper

    def translate_evidence(self, evidence, *, allow_network: bool = True):
        """Translate an Evidence item's title and excerpt in-place when non-English."""
        if evidence.source_title:
            evidence.source_title = self.translate_to_english(
                evidence.source_title, allow_network=allow_network
            )
        if evidence.excerpt:
            evidence.excerpt = self.translate_to_english(
                evidence.excerpt, allow_network=allow_network
            )
        return evidence

    def _translate_with_ollama(self, text: str) -> Optional[str]:
        if self.llm is None or getattr(self.llm, "_is_online", None) is False:
            return None
        try:
            health = self.llm.check_health()
            if not health.get("online") or not health.get("model_available"):
                return None
            prompt = (
                "Translate the following academic text accurately into English. "
                "Return only the English translation without commentary.\n\n"
                f"{text[:3500]}"
            )
            response = self.llm.generate(prompt=prompt, json_format=False)
            return response.strip() if isinstance(response, str) and response.strip() else None
        except Exception as exc:
            logger.debug("Ollama translation fallback triggered: %s", exc)
            return None

    def _translate_with_http(self, text: str) -> Optional[str]:
        try:
            resp = requests.get(
                self._ENDPOINT,
                params={
                    "client": "gtx",
                    "sl": "auto",
                    "tl": "en",
                    "dt": "t",
                    "q": text[:3500],
                },
                timeout=self.timeout,
            )
            if resp.status_code != 200:
                return None
            payload = resp.json()
            if not isinstance(payload, list) or not payload or not isinstance(payload[0], list):
                return None
            detected_lang = payload[2] if len(payload) > 2 else None
            if detected_lang == "en":
                return text
            segments = [
                seg[0] for seg in payload[0]
                if isinstance(seg, list) and seg and isinstance(seg[0], str)
            ]
            joined = "".join(segments).strip()
            return joined or None
        except Exception as exc:
            logger.debug("HTTP translation unavailable: %s", exc)
            return None
