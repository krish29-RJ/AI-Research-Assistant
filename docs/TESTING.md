# Verification record

> **Latest local pre-launch pass (December 7, 2026):** Re-ran the full Python suite (385 passed, one Starlette/httpx deprecation warning), Python compileall, extension JavaScript syntax and runtime tests (7 passed), pip dependency consistency, Next.js lint, TypeScript, production build, full npm audit (0 vulnerabilities), and git diff whitespace checks. Live direct website-to-helper pairing and authenticated health checks passed; Ollama is running with qwen3.5:9b selected and the API reports ai_ready=true; local SearXNG is running and a live JSON query returned 26 results. The saved model preference was corrected from an uninstalled qwen3.5:2b to the already-installed qwen3.5:9b while preserving other settings. Secret-pattern review found no literal credential; the only match was a variable name in the legacy Tavily adapter. The extension signing key is ignored by Git. README and helper setup documentation were corrected to describe direct pairing without requiring the legacy extension. Remaining release gates: no standalone helper installer/background service, no fresh browser UI click-through in this pass, no physical Windows/Linux verification, no deployment, no Python vulnerability scanner, no Content Security Policy, and no installed all-minilm embedding model (PDF retrieval falls back to keyword search). No commit, push, or deployment was made.


> **Current status (December 7, 2026):** The application is now web-first. The original interface is served by Next.js from `web/public/index.html`; Vercel hosts only the frontend, and each visitor connects to a token-protected local Python helper. The Flutter desktop shell and desktop packaging code have been removed after pre-cleanup verification (32 Flutter tests passed, analysis clean, macOS Release build succeeded). Post-cleanup verification: **366 Python tests passed** after the web-readiness and visitor-setup regression checks; Next.js lint, TypeScript and production build passed; inline browser JavaScript syntax passed. Headless Chrome 158 paired with the local helper, navigated all five original pages, reported no JavaScript exceptions, and found no horizontal overflow at a 390px viewport. An authenticated offline research run using Ollama `qwen3.5:9b` and a test PDF passed upload, indexing, research, history restore, Markdown/HTML/PDF export and deletion. The local semantic embedding model `all-minilm` was not installed, so PDF retrieval correctly fell back to keyword search. SearXNG status detection reported `installation_required`; a fresh install and live SearXNG search were not completed in this audit. GitHub was not modified and nothing was deployed.

> **Final repository-wide release-readiness review (December 7, 2026):** The complete local Python suite passed (**366 passed**, one existing Starlette/httpx TestClient deprecation warning); Python `compileall` and `pip check` passed. Full `npm audit` reported **0 vulnerabilities**; Next.js ESLint, TypeScript and production build passed. Inline browser JavaScript syntax, `git diff --check`, source/deployed UI byte parity, and a read-only SQLite `PRAGMA integrity_check` all passed (`ok`). Corrected the UI pairing label to say session token, removed obsolete desktop build metadata from About, added regression assertions, and corrected API integration documentation. Ollama is detected and running locally. SearXNG is currently not installed in the project data directory, so live Online Mode web search remains unverified; its installation was not retried because a prior safety check blocked that operation. A fresh authenticated live browser-to-helper click-through, physical Windows/Linux tests, Python package vulnerability audit, GitHub publication and Vercel deployment remain unverified/not performed. Existing research data was not intentionally modified. No commit, push, branch creation or deployment occurred.

> **Additional web-readiness audit (December 7, 2026):** Re-ran the complete Python suite (**364 passed, one Starlette/httpx deprecation warning**), Python compilation, Next.js lint, TypeScript, and production build; all passed. `git diff --check` passed and `ui/index.html` remained byte-identical to `web/public/index.html`. A production Next.js server returned 307 from `/` to `/index.html`, and `/index.html` returned HTTP 200 with the original UI. A temporary isolated local helper started on loopback and its unauthenticated liveness endpoint returned HTTP 200 with `auth_required=true`; the authenticated live API probe was blocked by the execution safety layer and was not retried or bypassed. Automated authentication tests passed. Local Ollama was reachable and reported installed models; SearXNG was not running, and its installation/live search were not attempted. Updated stale desktop terminology, clarified that the pairing credential is a per-session token, and documented the current Chromium Local Network Access browser support caveat. The isolated audit data directory was removed, ports 3000/8000/18888 were free afterward, and the existing `data/` directory was preserved. No GitHub writes, commits, pushes, branches, or deployments occurred.

> **Final permitted audit update (December 7, 2026):** Found and fixed an upload-cleanup gap: unexpected PDF indexing/processing failures now return a generic HTTP 500 and clean the partial PDF and metadata sidecars in a `finally` block, including task-cancellation paths. Added a regression test proving the failed upload leaves no files behind. Focused security/runtime/upload suite: **121 passed**. Final post-fix verification: **365 Python tests passed**, Python compilation passed, `pip check` passed, Next.js lint passed, TypeScript passed, and the Next.js production build passed. npm direct dependencies are installed consistently. Inline browser JavaScript parses successfully with Node. The complete live SearXNG install/search, authenticated loopback probe, full fresh browser click-through, and physical Windows/Linux tests remain blocked by execution safety or unavailable environments; existing data was not touched.

> **Historical status note (December 3, 2026):** This document is a chronological verification log; dated sections below describe the state at the time they were recorded. The public GitHub Actions run #12 for base commit `906c3db` passed both macOS jobs and Linux, but Windows failed one Python test because its fixture tried to execute a Unix-style script as `Scripts/python.exe` (`WinError 216`). That fixture was corrected locally to create a real platform-native virtual environment; the focused regression test passed on macOS. These WebView/first-launch checks were part of the previous desktop-era architecture and are retained only as historical records.

Verified on November 26, 2026, using Python 3.13.5 on macOS.

## Automated tests

Command: `python -m pytest -q`

Result: **45 passed**.

| Area | Behaviors covered |
| --- | --- |
| arXiv | Metadata/DOI/PDF parsing, request parameters, empty feed, invalid XML, wrong response type, API error entries |
| Crossref | Search metadata, polite-pool email, DOI URL encoding, missing optional metadata, invalid JSON/schema |
| Search orchestration | Duplicate merge, partial results, empty results, complete provider failure, invalid queries/options |
| HTTP | 429/5xx retry, network timeout retry, permanent 403/404, response cleanup, long Retry-After, metadata size limit, arXiv pacing |
| PDF download | Real-PDF bytes through the complete pipeline, missing PDF link, paywall HTML, size limit, temporary-file cleanup |
| URL checks | Invalid URL schemes/credentials/ports, private DNS destinations and redirects to private hosts |
| PDF extraction | Page-local chunks and exact offsets, one-based page numbers, Roman page labels, stable local document IDs |
| Problem PDFs | Missing/corrupt PDFs, password-protected PDFs, blank and partially blank PDFs, file/page/chunk limits |
| CLI | Offline extraction JSON output and nonzero exit on a missing file |

These tests mock external HTTP responses so the suite works offline. The tests
create real small PDFs using ReportLab rather than pretending PDF parsing worked.
The provider fixtures are synthetic and labeled accordingly.

## Live checks

Command: `python examples/demo.py --live`

Observed results saved under `examples/outputs/`:

| Output | Observed result |
| --- | --- |
| `live_search.json` | `ok`; two arXiv and two Crossref records for the sample query |
| `live_doi.json` | `ok`; DOI `10.1038/nphys1170` resolved to a publication record |
| `live_pdf.json` | `ok`; downloaded arXiv paper `2105.02723v1`, extracted all 4 pages into 10 chunks |

Search ordering and results can change. The sample query is a relevance search,
not a guarantee of retrieving an exact paper title. The live PDF was selected
from the actual search results. The downloader's stored file remains under
`data/pdfs/` on this machine and is not needed to run offline tests.

The PDF parser emitted recovery messages about malformed numeric tokens in the
live paper. It still extracted nonempty text from every page. Extraction is not
a guarantee of perfect typography, table structure, formula recognition, or
reading order; the verification stage should inspect evidence in context.

## Sample artifacts

`python examples/demo.py` regenerates the two-page, clearly labeled synthetic
`examples/sample.pdf`, plus:

- `offline_pdf.json`: both physical pages, text and chunks.
- `missing_file.json`: a structured `file_not_found` error.
- `fixture_search.json`: normalized and deduplicated fixture metadata.

The sample PDF was rendered and visually checked. Assertions separately verify
that extracted page content and chunk offsets match the expected pages.

## Repeat the checks

```bash
source .venv/bin/activate
python -m pytest -q
python examples/demo.py
python examples/demo.py --live
```

Inspect `status`, `errors` and `warnings` in live JSON results: the demo saves
failures too, and its process exit code alone does not certify API availability.
External services and PDF access can change after this verification date.


## Latest integrated verification — November 30, 2026

Verified on the project Mac using Python 3.13.7 and Flutter 3.50.1 / Dart 3.14.0.

### Python backend and research tools

Command:

    PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider

Result: **78 passed**. One dependency warning remains: Starlette's TestClient
integration warns that using httpx is deprecated and recommends httpx2.

The added regression coverage checks:

- Re-indexing a local PDF is idempotent and does not duplicate chunks.
- No-match offline queries return no evidence instead of unrelated passages.
- Separate research runs do not reuse stale indexed evidence.
- A high retrieval score cannot independently verify an unrelated claim.
- Hybrid planning includes local PDF and online search tasks.
- Usable partial provider results are retained.
- HTML reports escape untrusted source content and reject unsafe links.
- PDF output safely handles markup-like source text.
- PDF upload rejects invalid files, oversized files, and unsafe filenames.
- The local-model synthesis contract accepts only claims linked to supplied evidence.

### Flutter

Commands and results:

| Check | Result |
| --- | --- |
| flutter analyze | Passed — no issues found |
| flutter test | Passed — 3 tests |
| flutter build macos --debug | Passed — macOS app bundle built |

The macOS Xcode build emitted a non-fatal warning that a generated Run Script
build phase has no declared outputs and will run on each build.

Android project scaffolding was generated. An Android APK build and actual
native Android model inference were not verified as part of this check.

### Remaining dependency warning

The Python suite emits the Starlette TestClient / httpx deprecation warning.
The application tests still pass; dependency modernization should be handled
as a separate compatibility change rather than replacing test dependencies
without confirming FastAPI/Starlette compatibility.


## Local history, mode cleanup and verification regression — November 30, 2026

Implemented after the previous integrated verification record.

### Python

Command:

    PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider

Result: **83 passed**. One existing Starlette TestClient/httpx deprecation warning remains.

Additional tests cover:

- SQLite report persistence across separate store instances (restart simulation).
- Searching history, reopening full reports and deleting saved items.
- API history list/open/delete routes and automatic save after a completed research run.
- Synthetic demonstration passages are not accepted as claim verification evidence.
- Opposite-polarity claims are marked conflicting, while a matching "no evidence" claim is not automatically treated as a conflict.

### Flutter and browser

- `flutter analyze`: passed, no issues found.
- `flutter test`: passed, 3 tests.
- Embedded browser JavaScript: `node --check` passed.
- Manual FastAPI integration test: passed for the three supported modes in the UI, removed Android simulation routes, local PDF run, automatic history save, search, reopen, delete, and synthetic-source rejection.
- `flutter build macos --debug`: passed after `flutter clean` and `flutter pub get`; the only remaining Xcode warning is the generated Flutter Assemble Run Script phase with no declared outputs.
- `git diff --check`: clean after final whitespace cleanup.

The history database is local at `data/research_history.sqlite3` by default and is excluded from Git. Browser UI click-through in Chrome remains a user-side visual check; the API endpoints and embedded JavaScript syntax were tested programmatically.


## Research relevance and Hybrid quality gate — November 30, 2026

### Automated regression coverage

The current suite contains **95 passing Python tests**. Added coverage verifies:

- Instruction words are removed from broad institution queries without dropping entity terms.
- The Newton School of Technology keyword-collision results are all rejected as unrelated.
- Relevant workflow-automation studies pass the title/abstract score threshold.
- Hybrid planning derives its online and local search topic from the uploaded PDF, not the user's comparison instruction.
- Irrelevant provider responses do not enter the evidence pool or count as successful research.
- Claim verification rejects an otherwise text-matching claim when its cited academic source is unrelated to the report topic.
- Crossref component records such as figures and supplementary items are filtered out.
- Crossref work type is preserved for report transparency.
- Markdown, HTML and PDF exports include the normalized topic, publication type, and heuristic relevance score.

### Live research checks

- Online query research about newton school of technology normalized to newton school technology. The returned arXiv and Crossref keyword-collision records were rejected; zero unrelated academic records entered the report. The system reported that relevant scholarly evidence was not found rather than presenting the collisions as findings.
- The uploaded 20-page n8n/Docker guide produced the Hybrid topic workflow automation. The local search retrieved relevant workflow passages, and the online search queried both arXiv and Crossref with the same document-derived topic.
- Crossref results were inspected: standalone figure and supplementary component records were excluded. Books and book chapters are retained only when topic-relevant and are identified by their publication type; this is not a peer-review check.

### Verification caveats

The relevance gate is a deterministic title/abstract term-coverage heuristic with a 0.70 threshold. It is intended to reject obvious keyword collisions, not to judge scientific quality, methodological rigor, or peer review. Synonyms and highly relevant papers that use different vocabulary may be missed. Hybrid reports without an available local synthesis model remain extractive and explicitly disclose that limitation.

The Python suite still emits one Starlette TestClient/httpx deprecation warning recommending httpx2; it does not fail the tests.


## Final verification after research relevance changes — November 30, 2026

- Python test suite: **95 passed**, with one existing Starlette TestClient/httpx deprecation warning.
- Flutter static analysis: passed, no issues found.
- Flutter tests: **3 passed**.
- Flutter macOS debug build: succeeded; app bundle created under flutter_ui/build/macos/Build/Products/Debug.
- Embedded browser JavaScript: passed node --check.
- Python compile check and git diff --check: passed.
- FastAPI integration using the uploaded n8n guide: plan and run endpoints returned HTTP 200; both local and online tasks used the PDF-derived topic workflow automation. The report contained six evidence passages from three distinct sources; History reopen returned HTTP 200.
- The same Hybrid report exported successfully as Markdown, HTML and PDF. All three formats included the research topic, relevance metadata and publication type where available.
- The Crossref figure/component result was excluded. The retained Crossref record is identified as a book chapter, not represented as a peer-reviewed journal article.
- The Newton School of Technology keyword-collision search returned no accepted academic papers; no unrelated records entered the report.
- No Git commit or push was made. The local branch and HEAD were left unchanged.

### Local Qwen synthesis check

A live synthesis call against the saved Hybrid evidence completed with the local qwen3.5:9b model. It returned structured JSON with evidence-linked claims; the project verifier independently labelled accepted claims as verified or conflicting. This validation did not save another item to the project History database.

Ollama's thinking mode is disabled for structured generation so Qwen3.5 returns final content in the response field rather than placing it only in a separate thinking field. Generation is bounded to a 1,024-token output budget and a 180-second timeout, configurable through OLLAMA_NUM_PREDICT and OLLAMA_TIMEOUT_SEC. Regression tests cover these settings.


## Final verification after duplicate academic-source filtering — December 1, 2026

### Automated checks

- Python test suite: **100 passed**.
- One existing Starlette TestClient/httpx deprecation warning recommends httpx2; it does not fail the suite.
- Flutter static analysis: passed, no issues found.
- Flutter tests: **3 passed**.
- Flutter macOS debug build: succeeded; the app bundle was created under flutter_ui/build/macos/Build/Products/Debug/ai_research_assistant.app.
- Python dependency check: no broken requirements.
- Python compile check, embedded browser JavaScript syntax check, and Git whitespace check: passed.

### Duplicate-source regression

A regression test returns the same academic paper from two separate subtasks, together with two distinct papers. The agent now skips the repeated paper before evidence creation and deep-PDF extraction. The test confirms three unique evidence records, three distinct sources, and a duplicate_papers_skipped execution-trace event.

### Hybrid live research check

The battery-storage paper, Privacy-Preserving Distributed Control for a Networked Battery Energy Storage System, was processed in Hybrid mode. Its title-derived topic was privacy-preserving distributed control networked battery energy storage system. The workflow indexed 39 pages into 51 chunks, retrieved four local passages, accepted three of five online academic records, extracted three additional PDF chunks, and produced ten evidence items. This run was executed directly against the agent and did not create another saved History record.

### Runtime and data safety

The local server was restarted to load the latest source code. The home page returned HTTP 200 and the health endpoint reported the backend and configured local Ollama model ready. The History database still contains two existing reports. The five uploaded PDFs, four downloaded PDFs, and three exported PDFs remain present. No user data was deleted by these checks.

No Git commit or push was made. Browser controls still need a direct Chrome click-through check; programmatic API workflows and JavaScript syntax have been checked.

> Historical record: this section describes the pre-Phase 4D Tavily implementation. Phase 4D replaced the default general-web provider with Local SearXNG. The current application does not require `TAVILY_API_KEY`; see the Phase 4D section below and `docs/SEARXNG_LOCAL_RUNTIME.md`.

## General web search integration verification — December 1, 2026

### Implementation checks

- Added the optional Tavily search provider using the official Search endpoint, Bearer authentication, basic search depth, bounded results, and no full-page raw-content or generated-answer request.
- Online Mode now places one general web search task before academic tasks. arXiv and Crossref remain separate providers; Hybrid Mode continues using local PDFs and academic providers only.
- Web results preserve title, URL, optional publication date, and search snippet. They use separate relevance and citation checks, and general-web records are never deduplicated into same-title academic records.
- Browser and Flutter Online Mode descriptions were updated. Browser evidence links and Flutter external source links are exposed. Markdown, HTML, and PDF exports retain source URLs.
- Missing Tavily configuration is recorded as provider_unavailable / missing_api_key without futile retries. Academic searches continue.
- Added .env.example. The actual .env file remains ignored by Git.

### Automated verification

- Python test suite: **111 passed**; one existing Starlette TestClient/httpx deprecation warning remains.
- Focused provider, HTTP, relevance, agent-regression, and report tests: **73 passed**.
- Flutter static analysis: no issues.
- Flutter tests: **3 passed**.
- Flutter macOS debug build: succeeded.
- Python dependency check: no broken requirements.
- Python AST syntax parsing: 34 files passed.
- Embedded browser JavaScript syntax check: passed.
- Git whitespace check: passed.

### Runtime checks and limitations

- Updated backend restarted successfully on port 8000; home page returned HTTP 200.
- The live Online Mode plan preview now returns search_web, search_arxiv, and search_crossref.
- web_search_available is currently false because this project has no .env file or TAVILY_API_KEY in the environment. Live Tavily requests cannot be verified until the owner supplies a key. Provider request, response parsing, missing-key handling, and agent routing are covered by mocked tests.
- ai_ready is currently false because no Ollama process is listening on 127.0.0.1:11434 at this verification. The backend remains healthy and serves the UI/API; local model synthesis will require Ollama to be started.
- No existing History records, uploaded PDFs, downloaded PDFs, or exports were deleted or rewritten by these tests.

No Git commit or push was made.


## Phase 4D — Local SearXNG runtime and search adapter (December 1, 2026)

- Added a per-user SearXNG component manager pinned to source commit `ac80ddb032691c723bdf0ecb4ab71848036a6cb7`, with isolated Python environment, explicit install approval, private loopback settings, status, startup, and owned-process shutdown.
- Native Waitress hosting is documented as experimental; upstream's current Granian support documentation is container-scoped. Docker is not made an end-user requirement; physical Windows/Linux validation remains a release gate.
- Changed the default `web` ResearchClient provider to SearXNG on loopback. The old Tavily adapter remains only as a legacy implementation and is not used by the default agent path.
- Runtime/installer tests cover loopback URL rejection, process ownership, port conflicts, settings generation, archive traversal protection, safe in-root symlinks, explicit approval, staged installation, Python version bounds, dependency filtering, import checks and existing-settings preservation.
- Actual macOS prototype integration: reused the pre-existing SearXNG source/venv from `/tmp/ai-research-assistant-searxng-poc`, started it through the new manager, observed HTTP 200 homepage and three JSON search results through `ResearchClient`, then stopped only the app-owned Waitress child. The temporary prototype itself was not replaced or installed into the app data folder.
- The new installer's source/dependency workflow is covered with a mocked source archive; a fresh live SearXNG installation has not been run in the user's app data folder. Windows and Linux have not been tested on physical hardware.


## Phase 4E — Native desktop packaging (December 1, 2026)

- Added a PyInstaller 6.22.3 one-folder FastAPI backend build and a native per-OS build script (`scripts/build_backend.py`, `scripts/build_desktop.py`).
- Pinned and SHA-256 verified standalone CPython 3.13.18 runtime archives for macOS ARM64/x64, Windows x64, and Linux x64/ARM64. The bundled runtime is used by SearXNG's local installer; packaged installs do not silently fall back to a separate system Python.
- Added packaged-backend smoke coverage for loopback health, bundled UI resource, hardware assessment, SearXNG runtime bootstrap Python, user app-data DB/uploads/exports, explicit installation approval, and clean shutdown.
- Added Windows and Linux Flutter desktop runner scaffolds and a native GitHub Actions build matrix. The workflow is configured but has not yet been run on GitHub in this session.
- Added desktop-parent supervision: the backend detects when its owning Flutter process exits and requests graceful Uvicorn shutdown. This protects against orphaned backend processes when UI dispose callbacks are skipped.
- **Mac verification:** 215 Python tests passed; 14 Flutter tests passed; Flutter analyzer clean; packaged sidecar built; packaged sidecar smoke passed; macOS release app built and ZIP assembled; `codesign --verify --deep --strict` passed for the ad-hoc signature; actual packaged app launch, local API readiness, bundled Python path, and normal Cmd+Q backend shutdown/port release all passed.
- The resulting Mac artifact is ad-hoc signed, not notarized, and retains the scaffold bundle ID `com.example.aiResearchAssistant`. It is a local test package, not an unrestricted Gatekeeper/public release.
- Windows/Linux binaries have not been built or tested on physical Windows/Linux in this session. Native CI runner execution, Windows/Linux SearXNG/Python compatibility, model runtime tests, and production code signing/notarization remain release gates.
- No new SearXNG component was installed and no model was downloaded during packaging verification. Existing research files and Ollama models were retained. No Git commit/push was made.


## Phase 4F — Cross-platform release archive verification (December 1, 2026)

- Added `scripts/verify_desktop_package.py` and integrated it into `scripts/build_desktop.py` after archive creation. The verifier checks that the final ZIP/TAR contains the platform launcher, frozen backend, bundled standalone Python executable and backend build metadata. On macOS/Linux it also checks executable permissions. It rejects duplicate/traversal paths, unsafe symlinks, unsupported special files, mismatched platform architecture and unexpected Python/PyInstaller metadata.
- Every verified archive now gets a sibling `.manifest.json` with platform, architecture, archive size and SHA-256 digest. The CI artifact upload includes both the archive and manifest.
- Updated GitHub Actions dependencies to `actions/checkout@v7`, `actions/setup-python@v7` and `actions/upload-artifact@v7`.
- Verifier regression tests: **8 passed**, including valid ZIP/TAR fixtures, directory-vs-file confusion, path traversal, unsafe symlink targets, missing execute permissions and target mismatch.
- Full Python suite: **223 passed**, one existing Starlette/httpx TestClient deprecation warning. Python compileall and `git diff --check` passed.
- Flutter analyzer: no issues. Flutter tests: **14 passed**. The packaging-related Dart files/tests pass the formatter check. A whole-tree formatter check reports two unrelated existing Flutter files would be reformatted; those files were not changed by this phase.
- Mac end-to-end packaging was rerun with `scripts/build_desktop.py --platform macos --skip-backend`. The existing packaged sidecar smoke test passed, Flutter Release build succeeded, ad-hoc code signing succeeded, and the final ZIP passed archive verification and `unzip -t`. The `.app` passed `codesign --verify --deep --strict`.
- Current Mac artifact: `dist/releases/AI-Research-Assistant-macos-arm64.zip` (102,892,417 bytes). SHA-256: `3d8c837b26ecaa4cea61687fdef7dadd1fe2541ee46bcc3df7f671a1c4309610`. Manifest: `dist/releases/AI-Research-Assistant-macos-arm64.zip.manifest.json`.
- Windows and Linux native builds have not been run. The workflow must be triggered on GitHub after the owner reviews, commits and pushes the changes. The Mac archive remains ad-hoc signed and not notarized; this is still a test package, not an unrestricted public release.
- No model was downloaded, no fresh SearXNG environment was installed, no personal research data was deleted, and no Git commit or push was made.


## Phase 4G — Native platform compatibility audit (December 1, 2026)

- Confirmed the Flutter macOS Release launcher was a universal `x86_64 arm64` binary while the bundled PyInstaller backend and standalone Python bootstrap were ARM64-only. This was inconsistent with the architecture label: an Intel Mac could start the UI slice but could not execute the ARM64 backend.
- Updated `scripts/build_desktop.py` to thin the Flutter launcher to the native build machine architecture before copying the backend and signing the app. The archive verifier now parses the Mach-O CPU type and rejects a launcher/backend architecture mismatch.
- Expanded `.github/workflows/desktop-build.yml` to four native build legs: macOS ARM64 (`macos-15`), macOS Intel (`macos-15-intel`), Windows x64 (`windows-2022`), and Linux x64 (`ubuntu-24.04`). Artifact names now include the CPU architecture. These CI jobs are configured but have not run because the local changes remain unpushed.
- Documented Windows' Microsoft Visual C++ v14 Redistributable x64 prerequisite and Linux GTK/system-library prerequisites. The ZIP/TAR packages do not silently install system-level dependencies.
- Added a negative regression test for a macOS app launcher whose Mach-O CPU type does not match the package's declared architecture. Archive-verifier focused tests: **9 passed**.
- Full Python suite: **224 passed**, one existing Starlette/httpx TestClient deprecation warning. Flutter analyzer: no issues. Flutter tests: **14 passed**. Python compileall and `git diff --check` passed.
- Rebuilt the macOS ARM64 package end to end. The Flutter launcher was thinned with `lipo -thin arm64`; `lipo -verify_arch arm64` passed; the app was re-signed ad-hoc; the archive verifier passed. Final ZIP: `dist/releases/AI-Research-Assistant-macos-arm64.zip` (102,848,016 bytes). SHA-256: `45dd9dc890007206fd5528632ba5f5772e68559fb9b4fe207d9d1816691516`.
- Native Intel Mac, Windows and Linux binaries remain unbuilt/unverified until the GitHub Actions matrix runs. Windows Visual C++ and Linux shared-library availability still need clean-machine verification. The Mac test ZIP is not Developer ID signed or notarized.
- No Git commit/push, model pull, fresh SearXNG install or research-data deletion occurred.


## Phase 4H — CI preflight and release verification (December 1, 2026)

- Audited the actual desktop GitHub Actions workflow and build/verifier scripts on the user's Mac before attempting any cross-platform release claims.
- Found a guaranteed CI formatting-gate failure: `dart format --output=none --set-exit-if-changed lib test` reported two already-modified Flutter files (`lib/models/research_models.dart` and `lib/screens/results_screen.dart`) as needing formatting. Applied the standard Dart formatter to those two files; no functional behavior was intentionally changed.
- Re-ran the whole Flutter formatter check: 17 files checked, zero changes required.
- Full Python suite: **224 passed**, one existing Starlette/httpx TestClient deprecation warning. Flutter analyzer: no issues. Flutter tests: **14 passed**. `git diff --check`: passed.
- Re-verified the existing macOS ARM64 ZIP with the final archive verifier: passed. Archive size: 102,848,016 bytes. SHA-256: `45dd9dc890007206fd5528632ba5f5772e68559fb9b4fe207d9d1816691516`. The manifest was refreshed.
- This phase did not run Windows, Linux or Intel macOS CI; those builds still require the workflow to run on native GitHub runners after the owner reviews, commits and pushes the changes. The existing Mac archive was verified but not rebuilt after the formatting-only source update.
- No Git commit/push, model download, fresh SearXNG installation or research-data deletion occurred.


## Phase 4I — Native CI build readiness (December 1, 2026)

- Audited the four-leg GitHub Actions matrix: macOS ARM64 (`macos-15`), macOS Intel (`macos-15-intel`), Windows x64 (`windows-2022`) and Linux x64 (`ubuntu-24.04`). GitHub's current runner documentation lists these labels and architectures.
- Found that the workflow only ran on pull requests, manual dispatch, and `desktop-v*` tags. Added pushes to `main` as a trigger so the native build matrix will run after the owner pushes the reviewed changes to the main branch.
- Parsed the workflow YAML successfully with Ruby's YAML parser. Verified the archive verifier's platform/architecture normalization, package-root expectations, and required backend/Python paths against the build script.
- Full Python suite: **224 passed**, one existing Starlette/httpx TestClient deprecation warning. Flutter analyzer: no issues. Flutter tests: **14 passed**. Whole Flutter formatting check: 17 files, no changes. Focused archive verifier tests: **9 passed**. `git diff --check`: passed.
- Existing macOS ARM64 ZIP passed final archive verification. Size: 102,848,016 bytes. SHA-256: `45dd9dc890007206fd5528632ba5f5772e68559fb9b4fe207d9d1816691516`.
- **Native CI builds have not yet run.** They will be triggered when the owner reviews and pushes the changes to `main`, or manually dispatches the workflow from GitHub. No Windows, Linux or Intel Mac build success is claimed.
- No Git commit/push, model download, fresh SearXNG installation or research-data deletion occurred.


## Browser UI Local SearXNG status wording — December 1, 2026

- Updated the browser Online Mode description to identify Local SearXNG as the general-web search provider; it no longer says a Tavily key is required.
- Updated the browser backend status badge to read the local SearXNG runtime endpoint and distinguish ready, not installed, installed-but-stopped, incomplete runtime, and installation-in-progress states.
- Kept the legacy Tavily adapter in source for compatibility; it is not the default `web` provider.
- Marked the older Tavily integration verification section above as historical and superseded by Phase 4D, rather than rewriting its original dated test record.
- Validation: embedded browser JavaScript passes `node --check`; the updated local server returns the new Online Mode description; `/api/runtime/searxng` correctly reports `installation_required` and `api_online: false` on this Mac.


## Browser UI Local SearXNG installation controls — December 1, 2026

- Added a Local web search engine card to the browser UI so the browser-based app now exposes the same SearXNG component manager as Flutter Device Compatibility.
- The card reads `GET /api/runtime/searxng` and displays whether SearXNG is not installed, installing, running, installed-but-stopped, failed, or needs inspection.
- The Install button presents an explicit confirmation describing the source/dependency download, app-data installation location, loopback binding, internet use, privacy boundary, Python version requirement, and experimental native Waitress hosting. It sends `approved: true` only after the user approves in the dialog. Opening or refreshing the page does not install or download anything.
- Added installation progress polling and Start/Stop controls. Stop is exposed only when the backend reports that the service is managed by this app; an independently running service is never offered for shutdown.
- Validation: browser JavaScript syntax, UI response and SearXNG status endpoint checks passed; install approval guard remains in place. A real installation is intentionally pending the user's explicit approval in the UI.


## SearXNG installer TLS certificate repair — December 1, 2026

- Diagnosed the Mac installer failure at 0%: the active Python had no configured OpenSSL CA file, so the default `urllib` HTTPS context rejected GitHub with `CERTIFICATE_VERIFY_FAILED`. The same machine successfully validated GitHub and PyPI when using the existing certifi CA bundle.
- Updated `SearXNGRuntimeManager` to use a verified SSL context backed by an explicitly configured CA file when supplied, or certifi otherwise. Certificate and hostname verification remain enabled. The same CA path is propagated to pip and the local SearXNG child process; no system certificate settings are modified.
- Added certifi as a runtime dependency, bundled its CA data in the PyInstaller backend, and added a package smoke-test assertion that the certifi CA file exists.
- Added regression coverage for the default HTTPS opener, strict certificate/hostname verification, configured CA bundle selection, and pip certificate environment.
- SearXNG-focused tests: **24 passed**. Full Python suite: **226 passed**, one existing Starlette/httpx TestClient deprecation warning. Flutter tests: **14 passed**; analyzer clean; formatter clean; `git diff --check` passed.
- Real TLS checks through the updated manager: GitHub homepage HTTP 200, PyPI package index HTTP 200, and the exact pinned SearXNG archive URL HTTP 200 after redirect to `codeload.github.com`.
- Rebuilt the PyInstaller backend on macOS ARM64; confirmed `_internal/certifi/cacert.pem` is present. Packaged-backend smoke test passed using the rebuilt backend and existing bundled Python runtime, including local API startup/shutdown and user-data path checks.
- Restarted the development backend on `127.0.0.1:8001` using the updated project virtual environment. The SearXNG status remains `installation_required`; no source archive or dependency installation was started during this repair. The user must refresh the browser UI and approve the install again.
- No Git commit/push, model download, SearXNG installation, system certificate changes, or research-data deletion occurred.


## Local SearXNG first live installation and search — December 1, 2026

- The user approved the in-app installation. The pinned source archive and local dependencies installed successfully into the project development app-data location; installer status reached `completed` at 100%. Installed version reports `2026.11.30+ac80ddb`, Python `3.13.7`, and Waitress available.
- Started SearXNG through `POST /api/runtime/searxng/start`; the manager reports `state=running`, `api_online=true`, `process_owner=managed_by_this_app`, and `can_stop=true`. Service binds only to `127.0.0.1:18888`.
- Direct JSON search for `artificial intelligence healthcare applications` returned HTTP 200 and 20 result entries.
- Live `ResearchClient` provider integration using the same query and all three sources returned `status=ok`, 5 general web results from local SearXNG, 5 arXiv results and 5 Crossref results, with no provider errors.
- This confirms the local search engine and provider integration. Full end-to-end browser Online research, including agent execution, evidence extraction and report generation, remains a separate manual test.
- This is a development-machine macOS result only. Windows/Linux native hosting, and the experimental Waitress deployment choice, remain release-validation items.


## Phase 2 — Research quality, report and UI improvements (December 1, 2026)

- Repository/data safety: expanded .gitignore to exclude the entire runtime data tree, including SearXNG source/configuration, per-user logs, databases, uploads and generated exports. Verified the active SearXNG settings file, local logs and research-history database are ignored; tracked fixtures under examples remain separate.
- Evidence quality: added reusable passage cleaning/substantive-evidence checks for publisher copyright, permissions, terms-of-use and short metadata fragments. Deep-PDF extraction now ranks substantive, topic-relevant passages and selects up to three distinct pages instead of blindly taking the first three chunks. Offline PDF search applies the same boilerplate filter.
- PDF chunking: chunk extraction now prefers paragraph and sentence boundaries, then whitespace, while retaining source page numbers and character offsets. Overlap remains bounded and word boundaries are preserved.
- Synthesis/verification: local-model context is source-diverse across available local PDF, deep PDF, arXiv, Crossref and web evidence before remaining slots are filled by relevance. The model can cite only passages included in its prompt. Each model finding is checked against its own supplied source IDs and research topic; unrelated sources can no longer validate a finding by being present elsewhere in the pool.
- Claim assessment: claim verification now rejects metadata-only or boilerplate excerpts as substantive support. Its reader-facing label is TEXTUALLY SUPPORTED (HEURISTIC) rather than TEXT MATCHED; conflict, insufficient and not-assessed outcomes are described explicitly. The report states that deterministic checks are not scientific validation or peer review.
- Report exports: rewrote Markdown, HTML and PDF output to use numbered source references instead of internal evidence/claim IDs, reader-friendly source labels and explicit metadata-only notes. Removed the confidence percentage from reader-facing claim output. All evidence sources are included in PDF (not capped at eight); source blocks are kept together across PDF pages and the claims table has repeat headers.
- Browser UI: refreshed the workspace hierarchy, responsive layout, focus states and privacy cue. The SearXNG manager hides installation progress after completion and displays a compact running/stopped state. Report findings, claims and sources use the same numbered references.
- Flutter UI: removed the stale Tavily key requirement and Mac-only mode wording, added a local-first research introduction and responsive mode cards, aligned claim/source labels with browser/export output, hid completed-install progress, and cancelled SearXNG polling when the Device Compatibility screen is disposed.
- Regression coverage: added browser UI state/content checks, PDF publisher-boilerplate tests, local-model finding-to-source validation, all-source numbered export coverage (10 sources), and Flutter result-screen tests for hidden internal IDs and metadata-only records.
- Verification: full Python suite 233 passed with one existing Starlette/httpx TestClient deprecation warning. Flutter formatter check: 18 files, no changes; Flutter analyzer: no issues; Flutter tests: 15 passed. Browser inline JavaScript passes node --check. git diff --check passes.
- Test isolation: two SearXNG runtime tests previously assumed port 18888 was unused. They now allocate temporary loopback ports so the test suite can run alongside the user's actual local SearXNG service without stopping it.
- Limitations: this phase has not yet rebuilt the final downloadable desktop release or run native Windows/Linux/Intel Mac CI. The current 8001 browser server must be restarted to load the new Python research pipeline; the user should refresh the browser UI afterward. No commit or push was made.

### Live local research validation (December 1, 2026)

- After adding the IEEE-specific reuse-notice patterns, a full live agent run using the local Ollama model and installed SearXNG completed with 3 distinct web sources, 3 evidence passages, 3 findings and 3 claims. All claims were marked textually supported by the current heuristic verifier; all findings carried a source reference; no publisher permission/copyright phrases remained in the report evidence pool.
- The live run used only 3 web records after topic filtering; it did not retain arXiv/Crossref records in that run. The independent live ResearchClient provider test immediately before this run returned 5 SearXNG web, 5 arXiv and 5 Crossref records with status=ok and no provider errors. Availability of records from each provider does not guarantee every individual agent query will pass the source relevance gate.
- Restarted the development backend and verified its automatic local SearXNG startup after the port preflight repair. The runtime health endpoint returns ready; the SearXNG runtime endpoint returns running, app-managed; the service listens only on 127.0.0.1:18888.


## Phase 4J — macOS ARM64 release packaging compatibility (December 1, 2026)

- Fixed `scripts/build_desktop.py` so macOS launcher architecture handling first inspects `lipo -info`. Already-thin ARM64 or x86_64 launchers are verified without attempting `lipo -thin`; universal launchers are thinned only when the requested slice exists; missing or unrecognized slices fail with an actionable error.
- Added `tests/test_build_desktop.py` coverage for already-thin binaries, universal binaries, missing requested architecture, and unrecognized `lipo` output.
- Regression checks: full Python suite **240 passed** (one existing Starlette/httpx TestClient deprecation warning); Flutter tests **15 passed**; Flutter analyzer clean; Dart formatter clean (18 files, zero changes); `git diff --check` clean.
- Rebuilt the macOS ARM64 PyInstaller backend and standalone CPython 3.13.18 runtime. Packaged-backend smoke test passed for local health, bundled UI, certifi CA bundle, hardware assessment, SearXNG bootstrap visibility, user-data paths, process shutdown and port release.
- Rebuilt Flutter macOS release app (238.7 MB), verified the launcher is ARM64-only, copied the backend sidecar, ad-hoc signed the app and created `dist/releases/AI-Research-Assistant-macos-arm64.zip`.
- Package verifier passed: archive size **102,884,486 bytes**, SHA-256 `80b262e963e5945a8027d1d53245cef6aeda2ef97d954c09fd1b3fa0a4e77d90`; manifest written next to the ZIP.
- Manual packaged-app check: launched the built `.app`, confirmed its bundled backend started on loopback port 53237, `/api/runtime/health` returned `ready`, and `/` returned HTTP 200. Terminated the desktop app and confirmed its child backend exited and released port 53237. Existing development backend on 8001 and SearXNG on 18888 remained running.
- Downloadable-ZIP installation check: extracted the newly built ZIP into a fresh temporary directory, verified the extracted app signature, launched that extracted app, and confirmed its bundled backend started on loopback port 53274 (`/api/runtime/health` returned `ready`; `/` returned HTTP 200). Closed the extracted app and confirmed its child backend exited and released the port. The temporary extraction was removed; the development backend and SearXNG remained running.
- Distribution limitation remains: the macOS app is ad-hoc signed, not Developer ID signed or notarized, and still uses bundle identifier `com.example.aiResearchAssistant`. This artifact is for local testing, not unrestricted public Gatekeeper distribution.
- No Git commit/push, model download, SearXNG reinstall, or research-data deletion occurred.


## Phase 4K — Linux headless desktop smoke-test correction (December 3, 2026)

- Investigated GitHub Actions desktop-build run #10 on commit `84c05c5`. macOS ARM64, macOS Intel and Windows x64 passed. Linux dependency installation, Python regression tests, Flutter formatting/analyzer/tests, Linux compilation and packaged-backend smoke test passed. The Linux job failed only in `scripts/smoke_test_linux_desktop.py` because its `xdotool --name` search used `ai_research_assistant`, while the GTK runner's actual window title is `AI Research Assistant`.
- Updated the smoke test to use a shared `WINDOW_TITLE` value matching `gtk_window_set_title`. Added a regression test that reads the native GTK runner source and guards against future title/matcher drift.
- Separated window detection from backend-process discovery and health readiness. The test now records the discovered backend port immediately, even before health is ready, so failure cleanup can still wait for and report port release.
- Improved failure diagnostics to report the expected window title, whether the matching window was found, whether the backend process was found, whether its health endpoint became ready, visible X11 window IDs/titles/classes/PIDs, and backend logs. Partial-startup cleanup now explicitly reports whether the tracked backend port was released.
- Added five Linux smoke-test regression tests covering the actual GTK title matcher, no-window behavior, X11 window diagnostics and title-contract alignment.
- Local validation on macOS: focused Linux smoke-test unit tests **13 passed**; full Python suite **396 passed** with one existing Starlette/httpx TestClient deprecation warning; Python compilation and `git diff --check` passed.
- GitHub Actions run #12 for base commit `906c3db` later passed the Ubuntu/Linux job, validating the GTK/Xvfb launch, window-close lifecycle, Linux TAR packaging and archive verification for that committed version. That result predates the current local `webview_all` integration; its Linux plugin build still requires a new Ubuntu workflow run after review and publication. No commit or push was made.


## Original workspace restoration and first-launch setup — December 3, 2026

- Restored the original product interface as the desktop workspace. The packaged Flutter shell displays `ui/index.html` through a same-origin local WebView at `/dev`. The original layout, styling and navigation remain the visual source of truth; subsequent targeted fixes (including the Research History deletion fix below) are made in that same HTML/JavaScript source. It retains Research, PDF Library, Research History, Settings and About navigation and the existing local `/api/...` calls.
- Added a first-launch prerequisite screen before the original workspace. It checks the local Ollama runtime, an installed model from the approved catalogue, and SearXNG availability. Existing Ollama services and installed models are reused. Missing Ollama is directed to the official installer; missing approved models and SearXNG require explicit approval before download/install. The setup screen displays progress, supports cancellation and rechecks services before opening the workspace.
- Added the embedded WebView bridge for same-origin navigation, native PDF file selection, native save dialogs for report downloads, JavaScript alert/confirm dialogs, and external-link handoff to the system browser.
- Cross-platform WebView integration uses `webview_all`: macOS WKWebView, Windows WebView2, Linux WebKitGTK 4.1. Added the Linux WebKitGTK development package to CI and documented Windows WebView2/Linux runtime prerequisites. Windows and Linux builds still require native CI runners; physical Windows/Linux installation and interactions were not exercised on this Mac.
- Automated verification on the Mac: Python suite **396 passed** (one existing Starlette TestClient/httpx deprecation warning); Flutter suite **32 passed**; `flutter analyze` clean; Dart formatting check clean for 28 files; macOS Debug and Release builds passed; Release code signature verification passed. First-launch widget coverage includes successful SearXNG installation auto-continuation, successful model download auto-continuation, reuse of existing prerequisites, and cancellation without an install request.
- Latest packaged macOS ARM64 release: `dist/releases/AI-Research-Assistant-macos-arm64.zip`. Package verifier passed (`verified: true`), size **104,425,807 bytes**, SHA-256 `3e17541c2b9a3c9751b38de4cfb9aa97fec8d7506dc9ca1bc47b985ac5185c1f`. It contains the frozen backend, standalone CPython 3.13.18 bootstrap, and original HTML UI. The source `ui/index.html` is 96,569 bytes with SHA-256 `3e39fceb0754e243a1583da7ccf77a1b133d4da82421721c06402cc25d99adbf`; the packaged `/dev` response returned those exact same bytes. The package is ad-hoc signed and not notarized.
- Manual macOS checks after aligning Debug/Profile/Release data access: the packaged Release app reuses the existing Ollama installation and its three installed models, keeps the existing preferred model `qwen3.5:9b` (the hardware profile warns that available RAM is below the preferred threshold), detects the already-installed SearXNG source/venv/settings in the shared per-user Application Support folder, starts that service, and reports it ready. It does not create a duplicate SearXNG install or redownload a model. The setup then automatically opens the original workspace. A live SearXNG JSON search for the generic query `machine learning` returned HTTP 200 and 24 results; one optional Wikidata engine timed out.
- The packaged Release backend health endpoint returned `ready`; `/dev` served the original page byte-for-byte; a screenshot of the visible app confirmed the original Research workspace and green `Backend and local AI: Ready · Local SearXNG: Ready` status. Native WebView PDF selection, report-save dialogs, JavaScript confirmation/alert dialogs and external-link routing compile and are wired, but an actual user-driven file-selection/download click-through remains pending.
- No Git commit or push was made. Working tree remains on `main` at `906c3db`; no user models or existing research data were removed.


## Research History deletion fix — December 3, 2026

- Replaced Research History's dependency on `window.confirm()` inside the embedded WebView with an in-page two-step Delete → Confirm delete / Cancel interaction. This avoids relying on the native JavaScript-confirm bridge for this action.
- The DELETE request now reads the API response, requires `deleted: true` before removing the report row, and shows the backend's error detail or HTTP status when deletion fails. On failure the report remains visible and the confirmation action can be retried.
- Updated `tests/test_browser_ui.py` to assert the inline confirmation/cancel controls and that Research History no longer calls `window.confirm()`. The relevant browser/API/history tests passed (**19 passed**); the complete Python suite passed (**396 passed**, one existing Starlette/httpx deprecation warning). Node `--check` passed for the page's inline JavaScript.
- Headless Chrome end-to-end against an isolated temporary database passed: Delete displayed the inline confirmation, Confirm delete removed the report row, the subsequent API GET returned **404**, and there were no JavaScript page errors.
- Packaged Release end-to-end also passed against the app's own backend and Application Support history database: one disposable test record was created, deleted through the UI, and verified absent (API **404**). The database count returned from **4** to its original **3**. No pre-existing report was deleted or modified.
- Rebuilt the macOS ARM64 Release app and ZIP. Code signature verification and package verification passed. Current ZIP: **104,425,817 bytes**, SHA-256 `d5f54759b2610c776f1f0a7caacd3714f86562c251723982e906b3da772c8af3`. Packaged `ui/index.html` is byte-for-byte identical to source.
- Restarted the packaged Release app. Its backend health endpoint reports `ready`; Ollama and SearXNG are running. The app remains open.
- No commit or push was made.


## PDF Library deletion fix — December 3, 2026

- Replaced the PDF Library Delete button's `window.confirm()` dependency with inline Delete → Confirm delete / Cancel controls, matching the working Research History pattern. This avoids relying on the embedded WebView's native JavaScript confirmation bridge.
- The DELETE request now parses the response and requires both `deleted: true` and the matching PDF ID before removing the row. On failure, the row remains visible and the API error is shown so the user can retry. On success, the in-memory list and visible card are updated, with a clear empty-library state when the final PDF is removed.
- Updated browser UI tests to verify the inline controls, cancellation action, no `window.confirm()` call in the PDF delete handler, and the backend-success guard. The relevant browser/API PDF deletion tests passed (**18 passed**). The complete Python suite passed (**397 passed**, one existing Starlette/httpx deprecation warning); Node `--check` and `git diff --check` passed.
- Headless Chrome end-to-end against a disposable PDF verified that Delete reveals Confirm delete / Cancel, Cancel leaves the PDF available, Confirm delete removes the row and file, the uncached content endpoint returns **404**, and no native JavaScript dialogs or page errors occur.
- Packaged Release end-to-end repeated the same flow against the app's own backend. The disposable test PDF and its metadata sidecar were removed; a fresh content request returned **404**. The source PDF was left intact. During the final app-data audit the managed copy of `n8n_automate_anything_visually_text_copy.pdf` was not present in the upload directory; an identical-content source copy was found at `~/Desktop/AI-Project/n8n_automate_anything_visually_text_copy.pdf` and re-imported through the app's upload API. The source SHA-256 is `74dd00454febef4b8c558685e24b3629ceef16336dc9dfc5633651dcbe0deb39`; the restored library item is 93,864 bytes, 20 pages and 20 indexed passages. It is now visible in the running app under a newly assigned library ID.
- Rebuilt the macOS ARM64 Release app and ZIP. Signature verification and package verification passed. Current ZIP: **104,426,701 bytes**, SHA-256 `dc688865b14c5a05112f32497b253b3708fe40de544de97bac7b0fa64e841905`. The packaged `ui/index.html` is byte-for-byte identical to source (100,702 bytes; SHA-256 `ffac842ffd6025856f556ec2b54b544c5f6668fb96b15ca41e4bc45c2624e972`).
- The packaged Release app remains running; backend health reports `ready`, Ollama is online, SearXNG is running, and PDF Library currently lists the restored 20-page PDF. No commit or push was made.


## Web conversion release-gate verification — December 7, 2026

- Re-ran the current Python suite after the web-conversion changes: **366 passed**, with one existing Starlette/httpx `TestClient` deprecation warning.
- Python `compileall` passed; `pip check` reported no broken requirements.
- Audited every pinned dependency in `requirements-dev.lock` with `pip-audit` using the lockfile directly: **no known vulnerabilities found**. The project itself is intentionally omitted from the lock (`--no-emit-package`); an environment-wide audit cannot resolve the local editable project distribution from PyPI, so the lockfile audit is the recorded dependency result. The audit emitted its normal advisory that `--no-deps` is supported but full dependency resolution is preferred.
- `npm audit --audit-level=moderate`: **0 vulnerabilities**. ESLint, TypeScript `npx tsc --noEmit`, and the Next.js production build passed.
- The inline JavaScript in `ui/index.html` parses successfully; `web/public/index.html` is byte-for-byte identical to the canonical UI; `git diff --check` passed.
- Non-blocking environment warning: npm reports an existing global `global-ignore-file` configuration key that a future npm major version will stop recognizing. It is outside the project and was not changed.
- This verification is local macOS ARM64 validation only. It does not replace the still-pending fresh SearXNG installation/live-search test, public HTTPS-to-loopback browser pairing, authenticated live helper test, physical Windows/Linux validation, or authorized GitHub/Vercel release steps. Do not interpret this section as a production deployment sign-off.


## Local web release-candidate verification — December 13, 2026

- Shared desktop runtime compatibility was restored while retaining optional local-helper authentication. The desktop's packaged-data paths, loopback port reservation and optional parent-process supervision remain available.
- Full Python suite after restoration and PDF regression work: **397 passed**, with one existing Starlette/httpx TestClient deprecation warning.
- Frontend clean install and checks: `npm ci`, four CSP tests, ESLint 10, TypeScript, npm audit (**0 vulnerabilities**) and Next.js production build all passed.
- Python dependency scan: `pip-audit -r requirements-dev.lock` reported **no known vulnerabilities**. A separate temporary Python 3.13 virtual environment installed the hash-locked dependencies and editable project, passed `pip check`, and imported the helper runtime.
- Live local checks: helper pairing and authenticated research planning passed; wrong origin/Host were rejected, invalid token returned HTTP 401, and valid local requests returned HTTP 200. Ollama `qwen3.5:9b` generated a response and local SearXNG search returned results.
- Full isolated offline workflow: upload/index a disposable two-page sample PDF, run offline AI research with `qwen3.5:9b`, save and restore History, and export Markdown/HTML/PDF all passed. Disposable upload and temporary audit data were removed.
- PDF Library “Open PDF” now fetches through the authenticated local helper, validates `application/pdf`, and opens a blob URL. The UI regression test and live authenticated PDF content/invalid-token checks passed. A CDP click-through was not completed.
- Production homepage: HTTP 200; all five pages rendered in headless Chrome; Connect action present; CSP/security headers present; zero CSP violations and zero JavaScript error lines.
- The working tree was snapshotted in a Git stash before fast-forwarding to the existing remote `web-version` head. The stash remains as a recovery snapshot. Local `main` is unchanged. No push or deployment has occurred yet.


---

# Browser-only web version — verification record

**Verification date:** 2026-12-18
**Scope:** `web/` static browser application on the existing `web-version` branch.
**Important:** This is a local pre-deployment verification record. It does not claim that the current production URL contains these changes.

## Automated checks

| Check | Result | Evidence |
|---|---|---|
| `npm test` | PASS — 42 tests, 0 failures, 0 skipped | Node test runner; includes privacy, PDF, provider, rate-limit, UI contract, CSP and export tests |
| `npm run lint` | PASS | ESLint exit code 0 |
| `npm run typecheck` | PASS | `tsc --noEmit` exit code 0 |
| `npm audit` | PASS — 0 vulnerabilities | npm audit output |
| `npm run build` | PASS | Next.js static export generated `out/`; routes `/` and `/_not-found` are static |

The build emits a WebLLM browser bundle of approximately 5.9 MB plus the app bundle. Model weights are downloaded separately by the visitor and are not included in the deployment.

## Browser and workflow checks

| Area | Result | Observed behavior |
|---|---|---|
| WebGPU detection | PASS | Chrome on MacBook Pro M4 exposed a real WebGPU adapter. |
| WebLLM 0.5B | PASS — inference executed | Qwen2.5 0.5B Instruct loaded from public model hosting/cache and performed on-device generation. |
| AI synthesis quality | FAIL — output withheld safely | The tested 0.5B model returned titles/copied or weakly supported text that failed citation/source-copy validation. The app showed an extractive source index and no unverified AI claims. |
| WebLLM 1.5B | BLOCKED | Download remained at approximately 18% / 151 MB during the test window and was stopped; no inference result is claimed. |
| Local AI planning | PASS | Model generated focused subqueries; deterministic query fallbacks are used when output is low quality. |
| PDF-only | PASS | Three subtasks executed against browser-local passages; network capture showed no Crossref/OpenAlex request. |
| Online | PASS | Three subtasks executed sequentially; Crossref/OpenAlex returned HTTP 200 responses; results were deduplicated and ranked. |
| Hybrid consent | PASS | Consent displayed all exact outbound queries. Cancelling consent produced zero provider requests; accepting it sent only the approved query strings. |
| PDF privacy | PASS | Browser network capture showed no PDF bytes, extracted text, passage, filename or report sent to an external provider. |
| Multiple PDFs | PASS | Two PDFs were loaded in one session and appeared in the temporary library. |
| Individual PDF removal | PASS | Removing one PDF removed its passages; a subsequent PDF-only run returned evidence only from the remaining PDF. |
| Page citations | PASS | Extracted passages retained source document IDs and page numbers. |
| Oversized PDF | PASS | A 31 MB test file was rejected against the 20 MB per-file limit. |
| Corrupt / image-only PDF | PASS | Corrupt files fail safely; image-only scanned pages are reported as unsupported text extraction. |
| Encrypted PDF | BLOCKED | No PDF encryption utility was available in the existing environment; no additional tool was installed. The UI documents that password-protected files must be unlocked and re-saved. |
| OCR | NOT APPLICABLE | Browser OCR is intentionally not implemented; scanned-image OCR limitation is disclosed. |
| Markdown / HTML / PDF export | PASS | All export paths were exercised; generated PDF was parsed and contained multiple pages and report content. |
| Session-only history | PASS | Default history disappeared after a page reload. |
| Optional saved reports | PASS | Saved report open/delete was exercised; persisted report data excluded PDF passages and extracted PDF text. |
| Data/cache separation | PASS | Clearing research data left the WebLLM model cache intact. |
| Cancellation | PASS | Cancel during local AI synthesis stopped the run, marked remaining subtasks cancelled and restored the Run button. Cancellation may take several seconds while the WebGPU stream stops. |
| Unsupported WebGPU | PASS — simulated | Removing `navigator.gpu` disabled model controls; PDF-only research remained usable without hosted AI fallback. |
| Responsive layout | PASS | Mobile/tablet emulation showed no document-level horizontal overflow. |
| Root route | PASS | Static `/` route redirected to `/app.html` in local preview. |

## Known external and functional limitations

- The 0.5B model's inference works, but its evidence-grounded synthesis quality did not pass the app's validation in the observed run. The app intentionally withholds weak claims rather than presenting them as verified.
- The 1.5B model download did not complete; stronger-model inference is unverified.
- arXiv's public Atom API currently does not permit browser CORS from this static origin. The app links directly to arXiv search instead of proxying the request.
- OpenAlex anonymous access has a small free daily budget shared by the public IP/network. Crossref and OpenAlex availability/quotas can change; the app stops safely and does not use paid fallbacks.
- Scanned-image OCR is unsupported. Password-protected PDFs must be unlocked and re-saved.
- PDF export uses standard fonts and may replace non-Latin glyphs; Markdown and HTML preserve Unicode.
- The local browser tests do not verify Vercel's deployed CSP, response headers, production routing, production WebGPU model download, or production-domain workflows.

## Release status

The local static build and automated/browser tests above are evidence for the working tree only. GitHub commit/push, the associated Vercel deployment, production headers, production-domain smoke tests and full production workflow verification must be recorded separately after deployment. Do not treat this file as a production launch sign-off.
