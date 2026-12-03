import json

from core.schemas import Evidence
from core.translator import EnglishTranslator, looks_non_english
from research_tools.models import Paper


def _response(translated, language="id"):
    class FakeResponse:
        status_code = 200

        def json(self):
            return [[[translated, "", None, None, 10]], None, language]
    return FakeResponse()


def test_language_detection_handles_english_indonesian_and_non_latin():
    assert looks_non_english("Attention Is All You Need") is False
    assert looks_non_english("Solar panels convert sunlight into electricity.") is False
    assert looks_non_english("Penelitian ini bertujuan untuk mengetahui hiperrealitas dalam game.") is True
    assert looks_non_english("ANALISIS MDA FRAMEWORK PADA GAME POKEMON GO") is True
    assert looks_non_english("量子コンピュータの応用研究") is True


def test_http_translation_fallback_and_successful_cache(monkeypatch):
    calls = []
    source = "Penelitian ini bertujuan untuk mengetahui fenomena permainan."

    def fake_get(url, params=None, timeout=8):
        calls.append(params["q"])
        return _response("This research aims to understand the game phenomenon.")

    monkeypatch.setattr("core.translator.requests.get", fake_get)
    translator = EnglishTranslator(llm_client=None)
    assert translator.translate_to_english(source, allow_network=True) == "This research aims to understand the game phenomenon."
    assert translator.translate_to_english(source, allow_network=True) == "This research aims to understand the game phenomenon."
    assert calls == [source]


def test_external_translation_is_opt_in_by_default_for_text_and_papers(monkeypatch):
    source = "Penelitian ini bertujuan untuk mengetahui fenomena permainan."
    calls = []

    def fake_get(url, params=None, timeout=8):
        calls.append(params["q"])
        return _response("This research studies the game phenomenon.")

    monkeypatch.setattr("core.translator.requests.get", fake_get)
    translator = EnglishTranslator(llm_client=None)

    # Generic translation APIs must fail closed: a caller must explicitly
    # permit sending text to the external translation provider.
    assert translator.translate_to_english(source) == source

    paper = Paper(
        "doi:10.1234/private", "ANALISIS PENELITIAN", ["Author"],
        "2024", "crossref", "https://doi.org/10.1234/private",
        abstract=source,
    )
    translated = translator.translate_paper(paper)
    assert translated is not paper
    assert translated.title == paper.title
    assert translated.abstract == paper.abstract
    assert calls == []


def test_uploaded_pdf_evidence_never_uses_external_translation_even_when_opted_in(monkeypatch):
    source = "Penelitian ini bertujuan untuk mengetahui fenomena permainan."
    calls = []

    def fake_get(url, params=None, timeout=8):
        calls.append(params["q"])
        return _response("This research studies the game phenomenon.")

    monkeypatch.setattr("core.translator.requests.get", fake_get)
    evidence = Evidence(
        id="local-private-1",
        source_title="uploaded.pdf",
        source_type="local_pdf",
        citation="uploaded.pdf, Page 1",
        excerpt=source,
    )

    EnglishTranslator(llm_client=None).translate_evidence(evidence, allow_network=True)

    assert evidence.excerpt == source
    assert evidence.source_title == "uploaded.pdf"
    assert calls == []


def test_failed_translation_is_not_cached_and_can_be_retried(monkeypatch):
    source = "Penelitian ini bertujuan untuk mengetahui fenomena permainan."
    calls = []

    def fake_get(url, params=None, timeout=8):
        calls.append(params["q"])
        if len(calls) == 1:
            raise OSError("temporary network failure")
        return _response("This research studies the game phenomenon.")

    monkeypatch.setattr("core.translator.requests.get", fake_get)
    translator = EnglishTranslator(llm_client=None)
    assert translator.translate_to_english(source, allow_network=True) == source
    assert translator.translate_to_english(source, allow_network=True) == "This research studies the game phenomenon."
    assert len(calls) == 2


def test_long_text_is_translated_in_complete_bounded_segments(monkeypatch):
    source = ("Penelitian ini bertujuan untuk mengetahui dampak teknologi. " * 100)
    calls = []

    def fake_get(url, params=None, timeout=8):
        part = params["q"]
        calls.append(part)
        return _response("Translated: " + part)

    monkeypatch.setattr("core.translator.requests.get", fake_get)
    translator = EnglishTranslator(llm_client=None)
    result = translator.translate_to_english(source, allow_network=True)
    assert len(calls) >= 2
    assert all(0 < len(part) <= 3500 for part in calls)
    assert "Translated:" in result
    assert "teknologi." in "".join(calls)


def test_ollama_is_preferred_over_http(monkeypatch):
    def forbidden_http(*args, **kwargs):
        raise AssertionError("HTTP fallback must not run after a successful local translation")

    monkeypatch.setattr("core.translator.requests.get", forbidden_http)

    class LocalLLM:
        _is_online = True

        def check_health(self):
            return {"online": True, "model_available": True}

        def generate(self, **kwargs):
            return "Analysis of the MDA Framework in Pokemon Go."

    translator = EnglishTranslator(llm_client=LocalLLM())
    result = translator.translate_to_english("ANALISIS MDA FRAMEWORK PADA GAME POKEMON GO")
    assert result == "Analysis of the MDA Framework in Pokemon Go."


def test_translated_paper_is_a_copy_and_keeps_original_source_metadata(monkeypatch):
    paper = Paper(
        "doi:10.1234/paper", "ANALISIS MDA FRAMEWORK PADA GAME", ["Author"],
        "2024", "crossref", "https://doi.org/10.1234/paper",
        doi="10.1234/paper", abstract="Penelitian ini bertujuan untuk mengetahui fenomena permainan.",
    )
    translator = EnglishTranslator(llm_client=None)
    monkeypatch.setattr(
        translator, "_translate_with_http",
        lambda text: "English translation of academic material.",
    )
    translated = translator.translate_paper(paper, allow_network=True)
    assert translated is not paper
    assert translated.title == "English translation of academic material."
    assert paper.title == "ANALISIS MDA FRAMEWORK PADA GAME"
    assert paper.doi == translated.doi == "10.1234/paper"


def test_short_english_text_is_returned_without_network(monkeypatch):
    def forbidden_http(*args, **kwargs):
        raise AssertionError("English text should not trigger translation")

    monkeypatch.setattr("core.translator.requests.get", forbidden_http)
    translator = EnglishTranslator(llm_client=None)
    assert translator.translate_to_english("Attention Is All You Need") == "Attention Is All You Need"
