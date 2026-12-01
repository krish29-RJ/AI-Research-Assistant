from core.research_history import ResearchHistoryStore
from core.schemas import ResearchMode, ResearchReport


def make_report(query: str = "Battery energy storage") -> ResearchReport:
    return ResearchReport(
        query=query,
        mode=ResearchMode.OFFLINE_MAC,
        executive_summary="A saved test summary.",
        findings=["Batteries store energy."],
        evidence_pool=[],
        claims=[],
        execution_trace=[],
        total_sources_consulted=0,
        total_retries=0,
    )


def test_report_history_persists_across_store_instances(tmp_path):
    database = tmp_path / "history.sqlite3"
    first_store = ResearchHistoryStore(database)
    report = make_report()

    report_id = first_store.save(report)
    assert report.history_id == report_id

    # A new store instance simulates restarting the application.
    restarted_store = ResearchHistoryStore(database)
    loaded = restarted_store.get(report_id)
    assert loaded is not None
    assert loaded.query == "Battery energy storage"
    assert loaded.findings == ["Batteries store energy."]
    assert loaded.history_id == report_id


def test_history_search_and_delete(tmp_path):
    store = ResearchHistoryStore(tmp_path / "history.sqlite3")
    first_id = store.save(make_report("Battery storage systems"))
    store.save(make_report("Solar photovoltaic systems"))

    matches = store.list_reports(query="battery")
    assert len(matches) == 1
    assert matches[0]["id"] == first_id

    assert store.delete(first_id) is True
    assert store.get(first_id) is None
    assert store.delete(first_id) is False


def test_history_search_treats_like_wildcards_as_literal_text(tmp_path):
    store = ResearchHistoryStore(tmp_path / "history.sqlite3")
    exact_id = store.save(make_report("Battery 100%_efficient\\storage"))
    store.save(make_report("Battery 100X efficient storage"))

    assert [item["id"] for item in store.list_reports(query="100%_efficient")] == [exact_id]
    assert [item["id"] for item in store.list_reports(query="\\storage")] == [exact_id]
