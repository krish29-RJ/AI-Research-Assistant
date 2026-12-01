from pathlib import Path


def test_browser_ui_uses_local_search_and_platform_neutral_offline_mode():
    ui = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text(
        encoding="utf-8"
    )
    assert "Tavily key required" not in ui
    assert "Offline Mac Mode" not in ui
    assert "Saved locally on this Mac" not in ui
    assert "Private PDFs stay on this device" in ui
    assert "Local SearXNG" in ui


def test_browser_ui_hides_completed_searxng_install_progress():
    ui = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text(
        encoding="utf-8"
    )
    assert "if (install && installActive)" in ui
    assert "progressSection.hidden = true" in ui


def test_browser_report_uses_numbered_references_and_does_not_render_internal_ids():
    ui = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text(
        encoding="utf-8"
    )
    assert "const sourceNumbers = new Map" in ui
    assert "sourceRefs(c.evidence_ids)" in ui
    assert "escapeHtml(ev.id)" not in ui
    assert "TEXTUALLY SUPPORTED (HEURISTIC)" in ui
