import json
from unittest.mock import Mock

from core.agent import AutonomousResearchAgent
from core.schemas import ResearchMode
from core.translator import EnglishTranslator, looks_non_english
from research_tools.models import Paper, ToolResult


def test_looks_non_english_distinguishes_english_and_foreign_text():
    assert looks_non_english("Attention Is All You Need") is False
    assert looks_non_english("Solar panels convert sunlight into electricity.") is False
    assert looks_non_english("Penelitian ini bertujuan untuk mengetahui hiperrealitas dalam game.") is True
    assert looks_non_english("ANALISIS MDA FRAMEWORK PADA GAME POKEMON GO") is True
    assert looks_non_english("量子コンピュータの応用研究") is True


def test_translator_uses_http_fallback_and_caches(monkeypatch):
    calls = []

    class FakeResponse:
        status_code = 200

        def json(self):
            return [
                [["This research aims to study Pokemon Go.", "Penelitian ini...", None, None, 10]],
                None,
                "id",
            ]

    def fake_get(url, params=None, timeout=8):
        calls.append(params["q"])
        return FakeResponse()

    monkeypatch.setattr("core.translator.requests.get", fake_get)
    translator = EnglishTranslator(llm_client=None)
    source = "Penelitian ini bertujuan untuk mengetahui hiperrealitas dalam fenomena game Pokemon Go."
    translated = translator.translate_to_english(source)
    assert translated == "This research aims to study Pokemon Go."
    assert translator.translate_to_english(source) == "This research aims to study Pokemon Go."
    assert len(calls) == 1


def test_translator_prefers_online_ollama_before_http(monkeypatch):
    def fail_http(*args, **kwargs):
        raise AssertionError("HTTP fallback should not run when Ollama translates")

    monkeypatch.setattr("core.translator.requests.get", fail_http)

    class FakeLLM:
        _is_online = True

        def check_health(self):
            return {"online": True, "model_available": True}

        def generate(self, **kwargs):
            return "Analysis of the MDA Framework in Pokemon Go."

    translator = EnglishTranslator(llm_client=FakeLLM())
    result = translator.translate_to_english("ANALISIS MDA FRAMEWORK PADA GAME POKEMON GO")
    assert result == "Analysis of the MDA Framework in Pokemon Go."


def test_agent_translates_non_english_papers_to_english_findings(monkeypatch):
    indonesian_paper = Paper(
        paper_id="doi:10.36080/kvs.v2i1.5",
        title="ANALISIS MDA FRAMEWORK PADA GAME POKEMON GO",
        authors=["Author"],
        published="2024",
        source="crossref",
        url="https://doi.org/10.36080/kvs.v2i1.5",
        doi="10.36080/kvs.v2i1.5",
        abstract="Penelitian ini bertujuan untuk mengetahui hiperrealitas dalam fenomena game Pokemon Go.",
    )

    translations = {
        "ANALISIS MDA FRAMEWORK PADA GAME POKEMON GO": "MDA Framework Analysis on Pokemon Go Game",
        "Penelitian ini bertujuan untuk mengetahui hiperrealitas dalam fenomena game Pokemon Go.": (
            "This research aims to examine hyperreality in the Pokemon Go game phenomenon."
        ),
    }

    class FakeResponse:
        def __init__(self, text):
            self.status_code = 200
            self._text = text

        def json(self):
            return [[[self._text, "", None, None, 10]], None, "id"]

    monkeypatch.setattr(
        "core.translator.requests.get",
        lambda url, params=None, timeout=8: FakeResponse(translations[params["q"]]),
    )

    class FakeLLM:
        _is_online = False

        def generate(self, **kwargs):
            return json.dumps({
                "subtasks": [{
                    "task_id": "t1",
                    "goal": "Crossref",
                    "tool_name": "search_crossref",
                    "query": "pokemon game",
                }]
            })

    class FakeClient:
        def search(self, query, *, sources, limit):
            if sources == ("web",):
                return ToolResult("empty")
            return ToolResult("ok", papers=[indonesian_paper])

    agent = AutonomousResearchAgent(research_client=FakeClient(), ollama_client=FakeLLM())
    report = agent.run(
        "Pokemon games",
        mode=ResearchMode.ONLINE,
        max_subtasks=2,
        auto_extract_top_pdf=False,
    )
    assert len(report.evidence_pool) == 1
    assert report.evidence_pool[0].source_title == "MDA Framework Analysis on Pokemon Go Game"
    assert "hyperreality in the Pokemon Go game phenomenon" in report.evidence_pool[0].excerpt
    assert report.claims[0].verification_status == "verified"
