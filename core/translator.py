"""Translate public research metadata and evidence while preserving source provenance."""

from __future__ import annotations

from dataclasses import replace
import logging
import re
from typing import Optional

import requests

logger = logging.getLogger(__name__)

MAX_TRANSLATION_CHARS = 3500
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
    "yang", "dan", "ini", "itu", "untuk", "dalam", "pada", "adalah", "dengan",
    "dari", "ke", "di", "oleh", "sebagai", "penelitian", "menggunakan",
    "bertujuan", "mengetahui", "perkembangan", "pengaruh", "analisis",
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
    english_hits = sum(word in _ENGLISH_MARKERS for word in words)
    foreign_hits = sum(word in _NON_ENGLISH_MARKERS for word in words)
    if len(words) < 4:
        return foreign_hits >= 1 and english_hits == 0
    if foreign_hits >= 2 and foreign_hits > english_hits:
        return True
    return len(words) >= 6 and english_hits == 0


class EnglishTranslator:
    """Translate non-English text; outbound HTTP fallback is opt-in only."""

    _ENDPOINT = "https://translate.googleapis.com/translate_a/single"

    def __init__(self, llm_client=None, timeout: float = 8.0):
        self.llm = llm_client
        self.timeout = timeout
        self._cache: dict[str, str] = {}

    def translate_to_english(self, text: str, *, allow_network: bool = False) -> str:
        """Translate complete text, returning the untouched source if translation fails."""
        if not isinstance(text, str) or not text.strip() or not looks_non_english(text):
            return text
        cached = self._cache.get(text)
        if cached is not None:
            return cached

        translated_parts = []
        for part in self._split_text(text):
            leading_length = len(part) - len(part.lstrip())
            trailing_length = len(part) - len(part.rstrip())
            leading = part[:leading_length]
            trailing = part[len(part) - trailing_length:] if trailing_length else ""
            content_end = len(part) - trailing_length if trailing_length else len(part)
            content = part[leading_length:content_end]
            if not content:
                translated_parts.append(part)
                continue
            translated = self._translate_segment(content, allow_network=allow_network)
            # Do not cache incomplete/fallback output: a later attempt may succeed.
            if not translated:
                return text
            translated_parts.append(leading + translated + trailing)

        result = "".join(translated_parts)
        if result.strip():
            self._cache[text] = result
            return result
        return text

    @staticmethod
    def _split_text(text: str) -> list[str]:
        """Split at word boundaries so no request silently drops text past its limit."""
        parts = []
        remaining = text
        while len(remaining) > MAX_TRANSLATION_CHARS:
            boundary = remaining.rfind(" ", 1, MAX_TRANSLATION_CHARS + 1)
            if boundary < int(MAX_TRANSLATION_CHARS * 0.60):
                boundary = MAX_TRANSLATION_CHARS
            parts.append(remaining[:boundary])
            remaining = remaining[boundary:]
        if remaining:
            parts.append(remaining)
        return parts

    def _translate_segment(self, text: str, *, allow_network: bool) -> Optional[str]:
        translated = self._translate_with_ollama(text)
        if not translated and allow_network:
            translated = self._translate_with_http(text)
        if not isinstance(translated, str) or not translated.strip():
            return None
        return translated.strip()

    def translate_paper(self, paper, *, allow_network: bool = False):
        """Return a translated copy; the provider's original Paper remains unchanged."""
        translated = replace(paper)
        if translated.title:
            translated.title = self.translate_to_english(translated.title, allow_network=allow_network)
        if translated.abstract:
            translated.abstract = self.translate_to_english(translated.abstract, allow_network=allow_network)
        return translated

    def translate_evidence(self, evidence, *, allow_network: bool = False):
        """Translate evidence locally; uploaded-PDF text never uses external fallback."""
        if evidence.excerpt:
            # Local uploads are private user data. Do not let an accidental
            # network opt-in at a caller override that source-level guarantee.
            network_allowed = (
                allow_network and getattr(evidence, "source_type", None) != "local_pdf"
            )
            evidence.excerpt = self.translate_to_english(
                evidence.excerpt, allow_network=network_allowed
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
                "Preserve names, numbers, citations, and technical terms. "
                "Return only the English translation without commentary.\n\n"
                f"{text}"
            )
            response = self.llm.generate(prompt=prompt, json_format=False)
            return response.strip() if isinstance(response, str) and response.strip() else None
        except Exception as exc:
            logger.debug("Ollama translation fallback triggered: %s", exc)
            return None

    def _translate_with_http(self, text: str) -> Optional[str]:
        try:
            response = requests.get(
                self._ENDPOINT,
                params={"client": "gtx", "sl": "auto", "tl": "en", "dt": "t", "q": text},
                timeout=self.timeout,
            )
            if response.status_code != 200:
                return None
            payload = response.json()
            if not isinstance(payload, list) or not payload or not isinstance(payload[0], list):
                return None
            detected_language = payload[2] if len(payload) > 2 else None
            if detected_language == "en":
                return text
            segments = [
                segment[0] for segment in payload[0]
                if isinstance(segment, list) and segment and isinstance(segment[0], str)
            ]
            joined = "".join(segments).strip()
            return joined or None
        except Exception as exc:
            logger.debug("HTTP translation unavailable: %s", exc)
            return None
