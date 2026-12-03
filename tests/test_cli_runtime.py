from types import SimpleNamespace

import pytest

import main
from core.app_settings import ApplicationSettings
from core.schemas import ResearchMode
from core.searxng_runtime.manager import SearXNGError


class FakeSettingsStore:
    def __init__(self, settings=None, error=None):
        self.settings = settings or ApplicationSettings()
        self.error = error

    def load(self):
        if self.error:
            raise self.error
        return self.settings


class FakeRuntime:
    base_url = "http://127.0.0.1:18888"

    def __init__(self, *, installed=True, api_online=False, start_error=None, action="started_by_this_app"):
        self.installed = installed
        self.api_online = api_online
        self.start_error = start_error
        self.action = action
        self.start_calls = 0
        self.shutdown_calls = 0
        self.worker_threads = 2

    def configure_worker_threads(self, worker_threads):
        self.worker_threads = worker_threads

    def status(self):
        return {"installed": self.installed, "api_online": self.api_online}

    def start(self):
        self.start_calls += 1
        if self.start_error:
            raise self.start_error
        return {"action": self.action}

    def shutdown(self):
        self.shutdown_calls += 1


def _agent():
    return SimpleNamespace(client=SimpleNamespace(web_search_enabled=None))


def test_cli_online_starts_previously_installed_searxng(capsys):
    agent = _agent()
    runtime = FakeRuntime()

    main._configure_cli_web_search(agent, runtime, FakeSettingsStore(), ResearchMode.ONLINE)

    assert agent.client.web_search_enabled is True
    assert runtime.start_calls == 1
    assert "Started the installed local SearXNG" in capsys.readouterr().out


def test_cli_respects_disabled_searxng_preference(capsys):
    agent = _agent()
    runtime = FakeRuntime()
    settings = ApplicationSettings(searxng_enabled=False)

    main._configure_cli_web_search(agent, runtime, FakeSettingsStore(settings), ResearchMode.ONLINE)

    assert agent.client.web_search_enabled is False
    assert runtime.start_calls == 0
    assert "disabled in application settings" in capsys.readouterr().out


def test_cli_does_not_install_missing_searxng(capsys):
    agent = _agent()
    runtime = FakeRuntime(installed=False)

    main._configure_cli_web_search(agent, runtime, FakeSettingsStore(), ResearchMode.ONLINE)

    assert agent.client.web_search_enabled is False
    assert runtime.start_calls == 0
    assert "not installed" in capsys.readouterr().out


def test_cli_reuses_an_online_service_even_when_component_is_not_installed():
    agent = _agent()
    runtime = FakeRuntime(installed=False, api_online=True, action="reused_existing_service")

    main._configure_cli_web_search(agent, runtime, FakeSettingsStore(), ResearchMode.ONLINE)

    assert agent.client.web_search_enabled is True
    assert runtime.start_calls == 1


def test_cli_startup_failure_falls_back_to_academic_providers(capsys):
    agent = _agent()
    runtime = FakeRuntime(start_error=SearXNGError("startup failed"))

    main._configure_cli_web_search(agent, runtime, FakeSettingsStore(), ResearchMode.ONLINE)

    assert agent.client.web_search_enabled is False
    assert "continuing with academic research providers" in capsys.readouterr().out


def test_cli_invalid_settings_fail_closed_without_overwriting_preferences(capsys):
    agent = _agent()
    runtime = FakeRuntime()

    main._configure_cli_web_search(
        agent, runtime, FakeSettingsStore(error=ValueError("invalid settings")), ResearchMode.ONLINE
    )

    assert agent.client.web_search_enabled is False
    assert runtime.start_calls == 0
    assert "web search is disabled" in capsys.readouterr().out


def test_cli_non_online_mode_does_not_start_searxng():
    agent = _agent()
    runtime = FakeRuntime()

    main._configure_cli_web_search(agent, runtime, FakeSettingsStore(), ResearchMode.HYBRID)

    assert agent.client.web_search_enabled is True
    assert runtime.start_calls == 0


def test_cli_always_cleans_up_managed_runtime_when_research_fails(monkeypatch, tmp_path):
    runtime = FakeRuntime()
    settings_store = FakeSettingsStore()

    class FakeAgent:
        def __init__(self, research_client):
            self.client = SimpleNamespace(web_search_enabled=None)
            self.llm = SimpleNamespace(num_ctx=8192)

        def run(self, **_kwargs):
            raise RuntimeError("research failed")

    monkeypatch.setattr(main, "SearXNGRuntimeManager", lambda: runtime)
    monkeypatch.setattr(main, "ApplicationSettingsStore", lambda _path: settings_store)
    monkeypatch.setattr(main, "get_data_dir", lambda: tmp_path)
    monkeypatch.setattr(main, "ResearchClient", lambda **_kwargs: object())
    monkeypatch.setattr(main, "AutonomousResearchAgent", FakeAgent)

    args = SimpleNamespace(
        mode="online", query="test", pdf=None, no_deep_extract=False,
        output=None, export_md=None, export_html=None, export_pdf=None,
    )
    with pytest.raises(RuntimeError, match="research failed"):
        main.run_cli(args)

    assert runtime.start_calls == 1
    assert runtime.shutdown_calls == 1



def test_cli_requires_explicit_flag_for_noninteractive_hybrid_run(monkeypatch, capsys):
    monkeypatch.setattr(main.sys, "stdin", SimpleNamespace(isatty=lambda: False))
    args = SimpleNamespace(approve_hybrid_external_search=False)

    assert main._confirm_hybrid_external_search(args) is False
    output = capsys.readouterr().out
    assert "arXiv and Crossref" in output
    assert "--approve-hybrid-external-search" in output


def test_cli_explicit_hybrid_flag_approves_without_prompt(monkeypatch):
    monkeypatch.setattr(main.sys, "stdin", SimpleNamespace(isatty=lambda: False))
    args = SimpleNamespace(approve_hybrid_external_search=True)

    assert main._confirm_hybrid_external_search(args) is True


def test_cli_interactive_hybrid_confirmation_requires_yes(monkeypatch):
    monkeypatch.setattr(main.sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("builtins.input", lambda _prompt: "no")
    args = SimpleNamespace(approve_hybrid_external_search=False)

    assert main._confirm_hybrid_external_search(args) is False

    monkeypatch.setattr("builtins.input", lambda _prompt: "yes")
    assert main._confirm_hybrid_external_search(args) is True


def test_cli_cancels_hybrid_before_creating_runtime_without_approval(monkeypatch):
    monkeypatch.setattr(main.sys, "stdin", SimpleNamespace(isatty=lambda: False))

    def runtime_must_not_start():
        raise AssertionError("No runtime should start when consent is missing.")

    monkeypatch.setattr(main, "SearXNGRuntimeManager", runtime_must_not_start)
    args = SimpleNamespace(
        mode="hybrid",
        approve_hybrid_external_search=False,
    )

    with pytest.raises(SystemExit, match="Hybrid research cancelled"):
        main.run_cli(args)
