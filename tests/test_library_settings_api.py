import json
import shutil

from fastapi.testclient import TestClient

from api import server
from core.app_settings import ApplicationSettings, ApplicationSettingsStore
from core.offline_analyzer import OfflinePDFAnalyzer
from core.research_history import ResearchHistoryStore
from core.schemas import ResearchMode, ResearchReport, SubTask


client = TestClient(server.app)


def _report(query: str) -> ResearchReport:
    return ResearchReport(
        query=query,
        mode=ResearchMode.ONLINE,
        executive_summary="A local test report.",
        findings=["A test finding."],
        evidence_pool=[],
        claims=[],
        execution_trace=[],
        total_sources_consulted=0,
        total_retries=0,
    )


def test_settings_are_validated_and_persisted_locally(tmp_path, monkeypatch):
    store = ApplicationSettingsStore(tmp_path / "settings.json")
    monkeypatch.setattr(server, "settings_store", store)

    class FakeSearXNGRuntime:
        def __init__(self):
            self.stop_calls = 0
            self.start_calls = 0

        def status(self):
            return {"installed": True, "api_online": False}

        def start(self):
            self.start_calls += 1
            return {"state": "running"}

        def stop(self):
            self.stop_calls += 1
            return {"state": "stopped"}

    runtime = FakeSearXNGRuntime()
    monkeypatch.setattr(server, "searxng_runtime", runtime)
    monkeypatch.setattr(server.ollama, "model", "qwen3.5:9b")
    monkeypatch.setattr(server.agent.llm, "model", "qwen3.5:9b")
    monkeypatch.setattr(server.agent.client, "web_search_enabled", True)

    defaults = client.get("/api/settings")
    assert defaults.status_code == 200
    assert defaults.json()["preferred_model"] == "qwen3.5:2b"
    assert "default_research_mode" not in defaults.json()
    assert "auto_extract_top_pdf" not in defaults.json()
    assert "save_research_history" not in defaults.json()
    assert defaults.json()["searxng_enabled"] is True
    assert "searxng_auto_start" not in defaults.json()

    payload = {
        "preferred_model": "qwen3.5:4b",
        "max_subtasks": 5,
        "searxng_enabled": False,
    }
    saved = client.put("/api/settings", json=payload)
    assert saved.status_code == 200
    assert saved.json() == payload
    assert store.load().model_dump() == payload
    assert server.ollama.model == "qwen3.5:4b"
    assert server.agent.llm.model == "qwen3.5:4b"
    assert server.agent.client.web_search_enabled is False
    assert runtime.stop_calls == 1
    assert runtime.start_calls == 0

    # The removed switches cannot be reintroduced through the settings API.
    attempts_to_restore_removed_preferences = client.put("/api/settings", json={
        **payload,
        "default_research_mode": "hybrid",
        "auto_extract_top_pdf": False,
        "save_research_history": False,
        "searxng_auto_start": False,
        "default_export_format": "pdf",
    })
    assert attempts_to_restore_removed_preferences.status_code == 422
    invalid = client.put("/api/settings", json={**payload, "max_subtasks": 99})
    assert invalid.status_code == 422
    unsafe_model = client.put("/api/settings", json={**payload, "preferred_model": "../remote"})
    assert unsafe_model.status_code == 422
    unapproved_model = client.put("/api/settings", json={**payload, "preferred_model": "made-up-model:latest"})
    assert unapproved_model.status_code == 422


def test_application_settings_use_standard_default_and_preserve_explicit_larger_model(tmp_path):
    store = ApplicationSettingsStore(tmp_path / "settings.json")

    assert store.load().preferred_model == "qwen3.5:2b"

    store.save(ApplicationSettings(preferred_model="qwen3.5:9b"))
    assert store.load().preferred_model == "qwen3.5:9b"


def test_legacy_disabled_preferences_are_ignored_without_losing_other_settings(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({
        "default_research_mode": "hybrid",
        "preferred_model": "ornith-1.5:9b",
        "max_subtasks": 4,
        "auto_extract_top_pdf": False,
        "save_research_history": False,
        "default_export_format": "html",
        "searxng_enabled": False,
        "searxng_auto_start": False,
    }))

    migrated = ApplicationSettingsStore(path).load()
    assert "default_research_mode" not in migrated.model_dump()
    assert migrated.preferred_model == "qwen3.5:2b"
    assert migrated.max_subtasks == 4
    assert "default_export_format" not in migrated.model_dump()
    assert migrated.searxng_enabled is False
    assert "searxng_auto_start" not in migrated.model_dump()
    assert "auto_extract_top_pdf" not in migrated.model_dump()
    assert "save_research_history" not in migrated.model_dump()


def test_pdf_extraction_and_history_saving_are_always_enabled(tmp_path, monkeypatch):
    settings_path = tmp_path / "settings.json"
    settings_path.write_text(json.dumps({
        "default_research_mode": "online",
        "preferred_model": "qwen3.5:9b",
        "max_subtasks": 3,
        "auto_extract_top_pdf": False,
        "save_research_history": False,
        "default_export_format": "markdown",
        "searxng_auto_start": False,
    }))
    settings = ApplicationSettingsStore(settings_path)
    history = ResearchHistoryStore(tmp_path / "history.sqlite3")
    old_id = history.save(_report("Previously saved report"))
    captured = {}

    def fake_run(**kwargs):
        captured.update(kwargs)
        return _report(kwargs["query"])

    monkeypatch.setattr(server, "settings_store", settings)
    monkeypatch.setattr(server, "history_store", history)
    monkeypatch.setattr(server.agent, "run", fake_run)

    # Even a legacy API client attempting to send false cannot turn extraction off.
    response = client.post("/api/research/run", json={
        "query": "Always save this report and extract paper evidence",
        "mode": "online",
        "auto_extract_top_pdf": False,
    })
    assert response.status_code == 200
    assert captured["auto_extract_top_pdf"] is True
    new_id = response.json()["history_id"]
    assert new_id
    assert history.get(old_id).query == "Previously saved report"
    assert history.get(new_id).query == "Always save this report and extract paper evidence"
    assert len(history.list_reports()) == 2


def test_pdf_library_lists_only_managed_uploads_and_opens_by_id(
    tmp_path, monkeypatch, sample_pdf
):
    upload_dir = tmp_path / "uploads"
    metadata_dir = tmp_path / "upload_metadata"
    upload_dir.mkdir()
    metadata_dir.mkdir()
    file_id = "a" * 32
    stored_pdf = upload_dir / f"{file_id}.pdf"
    shutil.copyfile(sample_pdf, stored_pdf)
    (metadata_dir / f"{file_id}.json").write_text(json.dumps({
        "original_filename": "Solar research.pdf",
        "page_count": 2,
        "chunks_indexed": 2,
        "uploaded_at": "2026-12-01T12:00:00+00:00",
    }))
    monkeypatch.setattr(server, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(server, "UPLOAD_METADATA_DIR", metadata_dir)

    listed = client.get("/api/library/pdfs")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    item = listed.json()["items"][0]
    assert item["id"] == file_id
    assert item["filename"] == "Solar research.pdf"
    assert item["page_count"] == 2
    assert item["chunks_indexed"] == 2
    assert item["file_path"] == str(stored_pdf.resolve())

    opened = client.get(f"/api/library/pdfs/{file_id}/content")
    assert opened.status_code == 200
    assert opened.headers["content-type"] == "application/pdf"
    assert opened.content.startswith(b"%PDF-")
    assert client.get("/api/library/pdfs/../../etc/passwd/content").status_code in (404, 422)


def test_pdf_library_supports_search_and_reports_legacy_uploads(
    tmp_path, monkeypatch, sample_pdf
):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    file_id = "b" * 32
    shutil.copyfile(sample_pdf, upload_dir / f"{file_id}.pdf")
    monkeypatch.setattr(server, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(server, "UPLOAD_METADATA_DIR", tmp_path / "missing-metadata")

    listed = client.get("/api/library/pdfs", params={"query": "Imported PDF"})
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["filename"] == f"Imported PDF ({file_id[:8]})"


def test_pdf_upload_cleans_up_when_indexing_raises_unexpected_error(
    tmp_path, monkeypatch, sample_pdf
):
    upload_dir = tmp_path / "uploads"
    metadata_dir = tmp_path / "upload_metadata"
    monkeypatch.setattr(server, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(server, "UPLOAD_METADATA_DIR", metadata_dir)

    def fail_indexing(_file_path):
        raise RuntimeError("simulated indexing failure")

    monkeypatch.setattr(server, "_index_uploaded_pdf", fail_indexing)
    response = client.post(
        "/api/research/upload-pdf",
        files={"file": ("failure-case.pdf", sample_pdf.read_bytes(), "application/pdf")},
    )

    assert response.status_code == 500
    assert response.json()["detail"] == (
        "The uploaded PDF could not be processed. No upload was retained."
    )
    assert list(upload_dir.glob("*")) == []
    assert list(metadata_dir.glob("*")) == []


def test_pdf_upload_writes_original_filename_metadata(tmp_path, monkeypatch, sample_pdf):
    upload_dir = tmp_path / "uploads"
    metadata_dir = tmp_path / "upload_metadata"
    monkeypatch.setattr(server, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(server, "UPLOAD_METADATA_DIR", metadata_dir)

    response = client.post(
        "/api/research/upload-pdf",
        files={"file": ("A paper with spaces.pdf", sample_pdf.read_bytes(), "application/pdf")},
    )
    assert response.status_code == 200
    stored_path = response.json()["file_path"]
    stored_pdf = __import__("pathlib").Path(stored_path)
    file_id = stored_pdf.stem
    metadata_path = metadata_dir / f"{file_id}.json"
    assert metadata_path.is_file()
    metadata = json.loads(metadata_path.read_text())
    assert metadata["original_filename"] == "A paper with spaces.pdf"
    assert metadata["page_count"] == response.json()["details"]["page_count"]
    stored_pdf.unlink()
    metadata_path.unlink()


def test_enabled_searxng_automatically_starts_at_application_launch(tmp_path, monkeypatch):
    import asyncio

    settings = ApplicationSettingsStore(tmp_path / "settings.json")
    settings.save(ApplicationSettings(searxng_enabled=True))
    monkeypatch.setattr(server, "settings_store", settings)

    class FakeSearXNGRuntime:
        started = False
        shutdown_called = False

        def status(self):
            return {"installed": True}

        def start(self):
            self.started = True
            return {"state": "running"}

        def shutdown(self):
            self.shutdown_called = True

    runtime = FakeSearXNGRuntime()
    monkeypatch.setattr(server, "searxng_runtime", runtime)

    async def exercise_lifespan():
        async with server.app_lifespan(server.app):
            assert server.agent.client.web_search_enabled is True

    asyncio.run(exercise_lifespan())
    assert runtime.started is True
    assert runtime.shutdown_called is True


def test_disabled_searxng_does_not_auto_start_at_application_launch(tmp_path, monkeypatch):
    import asyncio

    settings = ApplicationSettingsStore(tmp_path / "settings.json")
    settings.save(ApplicationSettings(searxng_enabled=False))
    monkeypatch.setattr(server, "settings_store", settings)

    class FakeSearXNGRuntime:
        started = False
        shutdown_called = False

        def status(self):
            return {"installed": True}

        def start(self):
            self.started = True
            return {"state": "running"}

        def shutdown(self):
            self.shutdown_called = True

    runtime = FakeSearXNGRuntime()
    monkeypatch.setattr(server, "searxng_runtime", runtime)

    async def exercise_lifespan():
        async with server.app_lifespan(server.app):
            assert server.agent.client.web_search_enabled is False

    asyncio.run(exercise_lifespan())
    assert runtime.started is False
    assert runtime.shutdown_called is True


def test_disabling_searxng_keeps_academic_search_as_fallback():
    from core.agent import AutonomousResearchAgent
    from core.schemas import SubTask
    from research_tools.models import ToolResult

    class DisabledWebClient:
        web_search_enabled = False

        def __init__(self):
            self.sources_used = []

        def search(self, query, *, sources, limit):
            self.sources_used.append(tuple(sources))
            return ToolResult("empty")

    research_client = DisabledWebClient()
    agent = AutonomousResearchAgent(research_client=research_client)
    agent.research_topic = "renewable energy storage"
    task = SubTask(
        task_id="task-web-fallback",
        goal="Find general web information",
        tool_name="search_web",
        query="renewable energy storage",
        max_retries=0,
    )

    success, papers, retries = agent._execute_online_with_retry(task)

    assert success is False
    assert papers == []
    assert retries == 1  # One failed academic attempt; no web request is made.
    assert research_client.sources_used == [("arxiv", "crossref")]
    assert any(step.action == "web_search_disabled_fallback" for step in agent.execution_trace)


def test_enabling_searxng_starts_an_installed_service(tmp_path, monkeypatch):
    store = ApplicationSettingsStore(tmp_path / "settings.json")
    monkeypatch.setattr(server, "settings_store", store)

    class FakeSearXNGRuntime:
        def __init__(self):
            self.start_calls = 0

        def status(self):
            return {"installed": True, "api_online": False}

        def start(self):
            self.start_calls += 1
            return {"state": "running"}

        def stop(self):
            raise AssertionError("Enabling SearXNG must not stop it.")

    runtime = FakeSearXNGRuntime()
    monkeypatch.setattr(server, "searxng_runtime", runtime)

    response = client.put("/api/settings", json={
        "preferred_model": "qwen3.5:9b",
        "max_subtasks": 3,
        "searxng_enabled": True,
    })

    assert response.status_code == 200
    assert response.json()["searxng_enabled"] is True
    assert runtime.start_calls == 1
    assert server.agent.client.web_search_enabled is True


def test_plan_preview_respects_requested_max_subtasks(monkeypatch):
    tasks = [
        SubTask(
            task_id=f"task_{index}",
            goal=f"Research task {index}",
            tool_name="search_arxiv",
            query=f"research query {index}",
        )
        for index in range(1, 4)
    ]
    monkeypatch.setattr(server.agent.planner, "create_plan", lambda *args, **kwargs: tasks)

    response = client.post("/api/research/plan", json={
        "query": "test research topic",
        "mode": "online",
        "max_subtasks": 2,
    })

    assert response.status_code == 200
    assert [task["task_id"] for task in response.json()] == ["task_1", "task_2"]




def test_corrupt_settings_fail_closed_without_overwriting_the_file(tmp_path):
    path = tmp_path / "settings.json"
    original = '{"searxng_enabled": true'
    path.write_text(original, encoding="utf-8")

    loaded = server._load_startup_settings(
        ApplicationSettingsStore(path), purpose="regression test"
    )

    assert loaded.searxng_enabled is False
    assert loaded.preferred_model == "qwen3.5:2b"
    assert path.read_text(encoding="utf-8") == original


def test_corrupt_settings_disable_web_search_and_skip_searxng_startup(
    tmp_path, monkeypatch
):
    import asyncio

    path = tmp_path / "settings.json"
    path.write_text("{invalid json", encoding="utf-8")
    monkeypatch.setattr(server, "settings_store", ApplicationSettingsStore(path))

    class FakeSearXNGRuntime:
        def __init__(self):
            self.status_calls = 0
            self.start_calls = 0
            self.shutdown_calls = 0

        def status(self):
            self.status_calls += 1
            return {"installed": True, "api_online": False}

        def start(self):
            self.start_calls += 1
            return {"state": "running"}

        def shutdown(self):
            self.shutdown_calls += 1

    runtime = FakeSearXNGRuntime()
    monkeypatch.setattr(server, "searxng_runtime", runtime)
    monkeypatch.setattr(server.ollama_model_manager, "shutdown", lambda: None)
    monkeypatch.setattr(server.ollama_runtime, "shutdown", lambda: None)
    monkeypatch.setattr(server.agent.client, "web_search_enabled", True)

    async def exercise_lifespan():
        async with server.app_lifespan(server.app):
            assert server.agent.client.web_search_enabled is False

    asyncio.run(exercise_lifespan())

    assert runtime.status_calls == 0
    assert runtime.start_calls == 0
    assert runtime.shutdown_calls == 1
    assert path.read_text(encoding="utf-8") == "{invalid json"


def test_corrupt_settings_can_be_recovered_with_an_explicit_valid_save(
    tmp_path, monkeypatch
):
    path = tmp_path / "settings.json"
    original = "{broken preferences"
    path.write_text(original, encoding="utf-8")
    store = ApplicationSettingsStore(path)
    monkeypatch.setattr(server, "settings_store", store)

    class FakeSearXNGRuntime:
        def __init__(self):
            self.stop_calls = 0

        def stop(self):
            self.stop_calls += 1
            return {"state": "stopped"}

    runtime = FakeSearXNGRuntime()
    monkeypatch.setattr(server, "searxng_runtime", runtime)

    unavailable = client.get("/api/settings")
    assert unavailable.status_code == 500
    assert path.read_text(encoding="utf-8") == original

    payload = {
        "preferred_model": "qwen3.5:9b",
        "max_subtasks": 3,
        "searxng_enabled": False,
    }
    recovered = client.put("/api/settings", json=payload)

    assert recovered.status_code == 200
    assert recovered.json() == payload
    assert store.load().model_dump() == payload
    assert path.read_text(encoding="utf-8") != original
    assert runtime.stop_calls == 1
    assert server.agent.client.web_search_enabled is False



def test_pdf_library_validates_corrupt_metadata_and_sorts_normalized_timestamps(
    tmp_path, monkeypatch, sample_pdf
):
    from datetime import datetime, timezone
    import os

    upload_dir = tmp_path / "uploads"
    metadata_dir = tmp_path / "upload_metadata"
    upload_dir.mkdir()
    metadata_dir.mkdir()
    ids = ["c" * 32, "d" * 32, "e" * 32]
    for file_id in ids:
        shutil.copyfile(sample_pdf, upload_dir / f"{file_id}.pdf")

    # This timestamp is 15:00 UTC, later than the second record's 14:30 UTC,
    # despite its earlier local clock time and negative offset.
    (metadata_dir / f"{ids[0]}.json").write_text(json.dumps({
        "original_filename": "Later in UTC.pdf",
        "page_count": 2,
        "chunks_indexed": 4,
        "uploaded_at": "2026-12-01T10:00:00-05:00",
    }))
    (metadata_dir / f"{ids[1]}.json").write_text(json.dumps({
        "original_filename": "Earlier in UTC.pdf",
        "page_count": 2,
        "chunks_indexed": 3,
        "uploaded_at": "2026-12-01T14:30:00Z",
    }))
    # Bad types must not leak into response fields or break sorting.
    (metadata_dir / f"{ids[2]}.json").write_text(json.dumps({
        "original_filename": ["not", "a", "filename"],
        "page_count": True,
        "chunks_indexed": -1,
        "uploaded_at": {"invalid": "timestamp"},
    }))
    fallback_time = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc).timestamp()
    os.utime(upload_dir / f"{ids[2]}.pdf", (fallback_time, fallback_time))

    monkeypatch.setattr(server, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(server, "UPLOAD_METADATA_DIR", metadata_dir)

    response = client.get("/api/library/pdfs")

    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["id"] for item in items] == [ids[0], ids[1], ids[2]]
    assert items[0]["uploaded_at"] == "2026-12-01T15:00:00.000000+00:00"
    assert items[1]["uploaded_at"] == "2026-12-01T14:30:00.000000+00:00"
    assert items[2]["uploaded_at"] == "2026-12-01T10:00:00.000000+00:00"
    assert items[2]["filename"] == f"Imported PDF ({ids[2][:8]})"
    assert items[2]["page_count"] == 2
    assert items[2]["chunks_indexed"] is None


def test_pdf_library_falls_back_for_invalid_timestamp_and_corrupt_json(
    tmp_path, monkeypatch, sample_pdf
):
    import os

    upload_dir = tmp_path / "uploads"
    metadata_dir = tmp_path / "upload_metadata"
    upload_dir.mkdir()
    metadata_dir.mkdir()
    invalid_date_id = "f" * 32
    corrupt_json_id = "9" * 32
    for file_id in (invalid_date_id, corrupt_json_id):
        shutil.copyfile(sample_pdf, upload_dir / f"{file_id}.pdf")

    (metadata_dir / f"{invalid_date_id}.json").write_text(json.dumps({
        "original_filename": "Invalid date.pdf",
        "page_count": 2,
        "chunks_indexed": 1,
        "uploaded_at": "not-a-date",
    }))
    (metadata_dir / f"{corrupt_json_id}.json").write_text("{broken json")
    expected_timestamp = 1796126400
    os.utime(upload_dir / f"{invalid_date_id}.pdf", (expected_timestamp, expected_timestamp))
    os.utime(upload_dir / f"{corrupt_json_id}.pdf", (expected_timestamp + 60, expected_timestamp + 60))

    monkeypatch.setattr(server, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(server, "UPLOAD_METADATA_DIR", metadata_dir)

    response = client.get("/api/library/pdfs")

    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 2
    assert items[0]["id"] == corrupt_json_id
    assert items[1]["id"] == invalid_date_id
    assert all(isinstance(item["uploaded_at"], str) for item in items)
    assert items[1]["uploaded_at"] == "2026-12-01T12:00:00.000000+00:00"


def test_delete_uploaded_pdf_removes_file_metadata_and_cached_index(
    tmp_path, monkeypatch, sample_pdf
):
    upload_dir = tmp_path / "uploads"
    metadata_dir = tmp_path / "upload_metadata"
    upload_dir.mkdir()
    metadata_dir.mkdir()
    file_id = "1234567890abcdef1234567890abcdef"
    stored_pdf = upload_dir / f"{file_id}.pdf"
    metadata_path = metadata_dir / f"{file_id}.json"
    temporary_metadata_path = metadata_path.with_name(metadata_path.name + ".tmp")
    shutil.copyfile(sample_pdf, stored_pdf)
    metadata_path.write_text(json.dumps({
        "original_filename": "Delete me.pdf",
        "page_count": 2,
        "chunks_indexed": 2,
        "uploaded_at": "2026-12-01T12:00:00+00:00",
    }))
    temporary_metadata_path.write_text("{temporary}")

    analyzer = OfflinePDFAnalyzer()
    indexed = analyzer.index_pdf(str(stored_pdf))
    assert indexed["success"] is True
    assert analyzer.indexed_documents
    assert analyzer.indexed_chunks

    monkeypatch.setattr(server, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(server, "UPLOAD_METADATA_DIR", metadata_dir)
    monkeypatch.setattr(server.agent, "offline_analyzer", analyzer)

    response = client.delete(f"/api/library/pdfs/{file_id}")

    assert response.status_code == 200
    assert response.json() == {
        "deleted": True,
        "id": file_id,
        "indexed_documents_removed": 1,
        "metadata_deleted": True,
    }
    assert not stored_pdf.exists()
    assert not metadata_path.exists()
    assert not temporary_metadata_path.exists()
    assert analyzer.indexed_documents == {}
    assert analyzer.indexed_chunks == []
    assert client.get("/api/library/pdfs").json()["total"] == 0
    assert client.get(f"/api/library/pdfs/{file_id}/content").status_code == 404


def test_delete_uploaded_pdf_rejects_invalid_missing_and_symlink_ids(
    tmp_path, monkeypatch, sample_pdf
):
    upload_dir = tmp_path / "uploads"
    metadata_dir = tmp_path / "upload_metadata"
    upload_dir.mkdir()
    metadata_dir.mkdir()
    outside_pdf = tmp_path / "outside.pdf"
    shutil.copyfile(sample_pdf, outside_pdf)
    symlink_id = "abcdefabcdefabcdefabcdefabcdefab"
    (upload_dir / f"{symlink_id}.pdf").symlink_to(outside_pdf)

    monkeypatch.setattr(server, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(server, "UPLOAD_METADATA_DIR", metadata_dir)

    invalid = client.delete("/api/library/pdfs/not-a-valid-id")
    missing = client.delete("/api/library/pdfs/00000000000000000000000000000000")
    symlink = client.delete(f"/api/library/pdfs/{symlink_id}")

    assert invalid.status_code == 404
    assert missing.status_code == 404
    assert symlink.status_code == 404
    assert outside_pdf.is_file()
    assert (upload_dir / f"{symlink_id}.pdf").is_symlink()
