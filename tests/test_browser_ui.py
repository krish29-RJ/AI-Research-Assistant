from pathlib import Path


def test_deployed_static_ui_matches_the_original_interface_source():
    root = Path(__file__).resolve().parents[1]
    assert (root / "ui" / "index.html").read_bytes() == (
        root / "web" / "public" / "index.html"
    ).read_bytes()


def test_next_root_serves_the_original_ui_without_a_localhost_rewrite():
    root = Path(__file__).resolve().parents[1]
    page = (root / "web" / "src" / "app" / "page.tsx").read_text(encoding="utf-8")
    config = (root / "web" / "next.config.ts").read_text(encoding="utf-8")
    assert 'redirect("/index.html")' in page
    assert "rewrites" not in config
    assert "127.0.0.1:8000" not in config


def test_browser_ui_uses_local_search_and_platform_neutral_offline_mode():
    ui = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text(
        encoding="utf-8"
    )
    assert "Tavily key required" not in ui
    assert "Offline Mac Mode" not in ui
    assert "Saved locally on this Mac" not in ui
    assert "PDF files stay on this device" in ui
    assert "Hybrid shares search terms with arXiv/Crossref after approval" in ui
    assert "Local SearXNG" in ui


def test_public_web_ui_pairs_with_a_loopback_helper_after_browser_permission():
    ui = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text(
        encoding="utf-8"
    )
    assert 'const LOCAL_API_BASE' in ui
    assert 'http://127.0.0.1:8000' in ui
    assert 'headers.set("X-Local-Auth", localApiToken)' in ui
    assert 'navigator.permissions.query({ name: "loopback-network" })' in ui
    assert 'targetAddressSpace: "loopback"' in ui
    assert 'permissionState === "granted"' in ui
    assert 'void prepareLocalConnection();' in ui
    assert 'python scripts/start_web_helper.py --origin ' in ui
    assert 'pairLocalConnector()' in ui
    assert '"/api/runtime/pair"' in ui
    assert 'No browser extension is required.' in ui
    assert 'Local Connector' in ui
    assert 'PAIR_LOCAL_HELPER' not in ui
    assert 'Install Chrome Extension' not in ui
    assert 'Paste the session token' not in ui


def test_browser_ui_does_not_show_obsolete_desktop_build_metadata():
    ui = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text(
        encoding="utf-8"
    )
    assert "Application build: 1.0.0+1" not in ui
    assert "Public web interface · Local research engine runs on your computer" in ui


def test_browser_ui_keeps_searxng_management_in_settings_not_the_old_device_card():
    ui = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text(
        encoding="utf-8"
    )
    assert 'id="searxngCard"' not in ui
    assert "Local web search engine" not in ui
    assert 'id="searxngActionBtn"' not in ui
    assert 'id="searxngRefreshBtn"' not in ui
    assert "function manageSearxng" not in ui
    assert "function refreshSearxngStatus" not in ui
    assert "function renderSearxngStatus" not in ui
    assert "local SearXNG plus arXiv & Crossref" in ui
    assert 'apiFetch("/api/runtime/searxng")' in ui


def test_browser_report_uses_numbered_references_and_does_not_render_internal_ids():
    ui = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text(
        encoding="utf-8"
    )
    assert "const sourceNumbers = new Map" in ui
    assert "sourceRefs(c.evidence_ids)" in ui
    assert "escapeHtml(ev.id)" not in ui
    assert "TEXTUALLY SUPPORTED (HEURISTIC)" in ui


def test_browser_plan_preview_is_next_to_controls_and_reports_progress():
    ui = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text(
        encoding="utf-8"
    )
    controls = ui.index('id="previewPlanBtn"')
    preview_panel = ui.index('id="progressPanel"')
    results_panel = ui.index('id="resultsCard"')
    history_panel = ui.index('id="historyCard"')

    assert controls < preview_panel < results_panel < history_panel
    assert 'id="searxngCard"' not in ui
    assert 'document.getElementById("resultsCard").scrollIntoView' in ui
    assert 'id="subtaskList" aria-busy="false"' in ui
    assert 'Generating your research plan' in ui
    assert 'previewBtn.disabled = true' in ui
    assert 'previewBtn.textContent = "Preview Plan"' in ui
    assert 'panel.scrollIntoView' in ui
    assert 'Failed to generate plan:' in ui
    assert 'max_subtasks: appSettings.max_subtasks' in ui


def test_research_query_editor_wraps_long_text_and_auto_expands():
    ui = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text(
        encoding="utf-8"
    )
    assert '<textarea id="queryInput" rows="3"' in ui
    assert 'label for="queryInput"' in ui
    assert '#queryInput {' in ui
    assert 'overflow-wrap: anywhere;' in ui
    assert 'overflow-x: hidden;' in ui
    assert 'max-height: 19rem;' in ui
    assert 'queryInput.addEventListener("input", resizeQueryInput)' in ui
    assert 'queryInput.style.height = nextHeight + "px"' in ui
    assert 'resizeQueryInput();' in ui
    assert 'id="queryInput" placeholder=' not in ui



def test_browser_ui_has_five_navigable_pages_and_shared_sidebar():
    ui = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text(
        encoding="utf-8"
    )
    for page in ("research", "library", "history", "settings", "about"):
        assert f'data-page-link="{page}"' in ui
        assert f'data-page-view="{page}"' in ui
    assert 'class="sidebar"' in ui
    assert '@media (max-width: 900px)' in ui
    assert '.app-shell { grid-template-columns: minmax(0, 1fr); }' in ui
    assert "function navigateToPage" in ui
    assert 'window.addEventListener("hashchange"' in ui


def test_browser_ui_wires_pdf_library_and_persistent_settings():
    ui = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text(
        encoding="utf-8"
    )
    assert 'id="libraryPdfFileInput"' in ui
    assert 'apiFetch("/api/library/pdfs?limit=200&query="' in ui
    assert 'data-pdf-action="use"' in ui
    assert 'data-pdf-action="delete"' in ui
    assert "function deleteLibraryPdf(fileId, libraryItem, confirmButton)" in ui
    assert "window.confirm(" in ui
    assert 'method: "DELETE"' in ui
    assert 'action === "delete"' in ui
    assert 'apiFetch("/api/settings")' in ui
    assert 'method: "PUT"' in ui
    assert "appSettings.max_subtasks" in ui
    assert 'id="autoExtractTopPdf"' not in ui
    assert 'id="saveResearchHistory"' not in ui
    assert "appSettings.auto_extract_top_pdf" not in ui
    assert "appSettings.save_research_history" not in ui
    assert "is always enabled for Online and Hybrid research" in ui
    assert "are always saved to local History" in ui
    assert 'id="defaultResearchMode"' not in ui
    assert "appSettings.default_research_mode" not in ui
    assert 'data-mode="online"' in ui
    assert 'data-mode="offline_mac"' in ui
    assert 'data-mode="hybrid"' in ui
    assert 'id="defaultExportBtn"' not in ui
    assert 'id="defaultExportFormat"' not in ui
    assert 'Download Markdown (.md)' in ui
    assert 'Download HTML (.html)' in ui
    assert 'Download PDF (.pdf)' in ui
    assert 'onclick="exportReport(\'markdown\')"' in ui
    assert 'onclick="exportReport(\'html\')"' in ui
    assert 'onclick="exportReport(\'pdf\')"' in ui
    assert ui.count('onclick="exportReport(') == 3
    assert "Print / Save as PDF" not in ui
    assert "window.print()" not in ui
    assert '<select id="preferredModel" name="preferred_model"' in ui
    assert 'type="text" maxlength="160" autocomplete="off" spellcheck="false"' not in ui
    assert 'id="modelCatalogue"' in ui
    assert 'data-model-action="benchmark"' in ui
    assert 'id="benchmarkResults"' in ui
    assert 'function renderBenchmarkResults()' in ui
    assert 'Tokens per second' in ui
    assert 'Generation time' in ui
    assert 'Total time' in ui
    assert 'modelBenchmarksInProgress' in ui
    assert 'benchmark-spinner' in ui
    assert 'data-model-action="download"' in ui
    assert 'id="searxngEnabled"' in ui
    assert 'id="searxngAutoStart"' not in ui
    assert "Local web search preferences" not in ui
    service_card = ui.index('id="searxngEnabled"')
    service_manager = ui.index('SearXNG service manager')
    assert service_manager < service_card
    assert 'id="searxngEnabled" type="button" aria-pressed="false"' in ui
    assert 'id="searxngToggleState">Disabled</span>' in ui
    assert 'function renderSearxngToggle(enabled)' in ui
    assert 'renderSearxngToggle(appSettings.searxng_enabled)' in ui
    assert 'getAttribute("aria-pressed") === "true"' in ui
    assert 'id="installSearxngBtn"' in ui
    assert 'id="startSearxngBtn"' in ui
    assert 'id="stopSearxngBtn"' in ui
    assert 'apiFetch("/api/runtime/models")' in ui
    assert 'apiFetch("/api/runtime/searxng")' in ui


def test_browser_report_renders_key_findings_with_numbered_source_references():
    ui = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text(
        encoding="utf-8"
    )
    assert 'id="findingsList"' in ui
    assert "const findings = Array.isArray(report.findings) ? report.findings : [];" in ui
    assert "findingsList.innerHTML = findings.length" in ui
    assert "readerText(finding)" in ui
    assert "No key findings were produced for this report." in ui


def test_browser_navigation_moves_focus_before_hiding_the_previous_page():
    ui = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text(
        encoding="utf-8"
    )
    assert "previousSection.contains(document.activeElement)" in ui
    assert 'nextSection.setAttribute("aria-hidden", "false")' in ui
    assert 'destinationHeading.focus({ preventScroll: true })' in ui


def test_browser_ui_uses_degraded_status_and_muted_disabled_button_styles():
    ui = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text(
        encoding="utf-8"
    )
    assert ".status-warning" in ui
    assert 'servicesReady ? "status-online" : "status-warning"' in ui
    assert 'button:disabled, button[aria-disabled="true"]' in ui
    assert 'label class="visually-hidden" for="historySearch"' in ui
    assert 'label class="visually-hidden" for="pdfLibrarySearch"' in ui


def test_history_displays_friendly_mode_names_and_clamps_long_queries():
    ui = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text(
        encoding="utf-8"
    )
    assert 'offline_mac: "Offline"' in ui
    assert "-webkit-line-clamp: 2;" in ui



def test_browser_ui_fails_closed_when_saved_settings_cannot_be_loaded():
    ui = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text(
        encoding="utf-8"
    )
    assert 'searxng_enabled: false' in ui
    assert 'aria-pressed="false"' in ui
    assert 'appSettings = { ...appSettings, searxng_enabled: false };' in ui
    assert 'renderSearxngToggle(false);' in ui
    assert "General web search is disabled until valid preferences are saved." in ui



def test_browser_hybrid_run_requires_approval_and_sends_the_consent_flag():
    ui = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text(
        encoding="utf-8"
    )
    assert 'if (currentMode === "hybrid")' in ui
    assert "hybridExternalSearchApproved = window.confirm(" in ui
    assert "if (!hybridExternalSearchApproved) return;" in ui
    assert "hybrid_external_search_approved: hybridExternalSearchApproved" in ui
    assert "local evidence passages" in ui


def test_browser_report_export_keeps_blob_url_alive_until_download_starts():
    ui = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text(
        encoding="utf-8"
    )
    export = ui.split("async function exportReport", 1)[1].split(
        'document.querySelectorAll("[data-page-link]")', 1
    )[0]
    assert export.index("a.click();") < export.index("window.setTimeout")
    assert "window.setTimeout(() => window.URL.revokeObjectURL(url), 1000);" in export
    assert "window.URL.revokeObjectURL(url);" not in export


def test_browser_ui_requires_confirmation_for_deletes_and_external_installs():
    ui = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text(
        encoding="utf-8"
    )
    pdf_delete = ui.split("async function deleteLibraryPdf", 1)[1].split(
        "function renderSearxngToggle", 1
    )[0]
    history_delete = ui.split("async function deleteResearchHistory", 1)[1].split(
        "async function checkHealth", 1
    )[0]
    model_download = ui.split("async function startModelDownload", 1)[1].split(
        "async function cancelModelDownload", 1
    )[0]
    searxng_action = ui.split("async function runSearxngAction", 1)[1].split(
        "async function saveAppSettings", 1
    )[0]

    assert "window.confirm(" not in pdf_delete
    assert 'data-pdf-action="confirm-delete"' in ui
    assert 'data-pdf-action="cancel-delete"' in ui
    assert "data.deleted !== true || data.id !== fileId" in pdf_delete
    assert "window.confirm(" not in history_delete
    assert 'data-history-action="confirm-delete"' in ui
    assert 'data-history-action="cancel-delete"' in ui
    assert 'action === "confirm-delete"' in ui
    assert "window.confirm(" in model_download
    assert "window.confirm(" in searxng_action
    assert 'JSON.stringify({ approved: true })' in searxng_action


def test_pdf_library_delete_uses_inline_confirmation_and_checks_backend_result():
    ui = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text(
        encoding="utf-8"
    )
    delete = ui.split("async function deleteLibraryPdf", 1)[1].split(
        "function renderSearxngToggle", 1
    )[0]
    actions = ui.split(
        'document.getElementById("pdfLibraryList").addEventListener("click", event => {',
        1,
    )[1].split('document.getElementById("appSettingsForm")', 1)[0]

    assert "window.confirm(" not in delete
    assert 'data-pdf-action="confirm-delete"' in ui
    assert 'data-pdf-action="cancel-delete"' in ui
    assert 'action === "confirm-delete"' in actions
    assert 'action === "cancel-delete"' in actions
    assert "data.deleted !== true || data.id !== fileId" in delete
    assert "libraryItem.remove();" in delete
    assert "Could not delete PDF:" in delete

def test_pdf_library_open_uses_authenticated_local_helper_fetch():
    ui = (Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text(
        encoding="utf-8"
    )
    opening = ui.split("async function openLibraryPdf", 1)[1].split(
        "async function deleteLibraryPdf", 1
    )[0]
    actions = ui.split(
        'document.getElementById("pdfLibraryList").addEventListener("click", event => {',
        1,
    )[1].split('document.getElementById("appSettingsForm")', 1)[0]

    assert 'data-pdf-action="open"' in ui
    assert 'if (action === "open")' in actions
    assert "void openLibraryPdf(id);" in actions
    assert 'window.open("about:blank", "_blank")' in opening
    assert 'apiFetch(' in opening
    assert '"/api/library/pdfs/" + encodeURIComponent(fileId) + "/content"' in opening
    assert 'contentType !== "application/pdf"' in opening
    assert "URL.createObjectURL(pdfBlob)" in opening
    assert "previewWindow.location.replace(objectUrl)" in opening
    assert 'escapeHtml(item.download_url)' not in ui
