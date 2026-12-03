# Desktop Packaging and Cross-platform Release Hardening

## Distribution architecture

The desktop application contains four app-owned local pieces:

1. Flutter native desktop shell. It starts the local backend, presents the first-launch prerequisite setup, and hosts the product interface in an embedded native WebView.
2. The original product interface at `ui/index.html`, including its existing HTML, CSS and JavaScript. The packaged app loads this exact page from the local backend's `/dev` route; it does not open Chrome or Safari.
3. A frozen PyInstaller one-folder FastAPI backend sidecar.
4. A standalone CPython 3.13.18 bootstrap runtime used only when the user explicitly installs local SearXNG and its private dependencies.

The original `ui/index.html` remains the visual source of truth. The native Flutter shell is responsible for startup checks and platform integration only. The WebView uses the same loopback origin as the API, so the existing `/api/...` requests continue to work without a hosted service. Native file selection handles the original PDF upload controls, save dialogs handle report downloads, JavaScript confirmation/alert dialogs preserve the existing flows, and external links open in the system browser. Desktop platform icons are generated from `packaging/icons/ai_research_assistant.svg`; macOS and Windows use native icon resources, and the Linux bundle ships `app_icon.png` beside its runner so GTK can load it at runtime.

The same `ui/index.html` page remains available from the explicit `/dev` route for browser-based development and QA. The packaged desktop app also embeds it inside its own window; it is no longer a separate legacy-only interface.

Ollama itself and large AI model files are not copied into the application installer. The app detects/reuses a user's local Ollama installation and model store or offers the user-controlled Ollama installer handoff and model manager. SearXNG source is downloaded and installed locally after explicit approval; it is never hosted by this project.

## Why one-folder

The Python backend is built with PyInstaller `--onedir` (a one-folder application). Its executable and all native/Python dependencies stay together in `backend/`. This layout is inspectable, easier to validate and sign than a self-extracting one-file backend, and allows the adjacent `backend/python/` interpreter to be located deterministically.

The macOS build thins the Flutter launcher to the native runner architecture (`arm64` or `x86_64`) before inserting the matching native PyInstaller backend and standalone Python runtime. This prevents an Intel launcher slice from being offered with an Apple-Silicon-only backend (or vice versa).

The final native app layout is:

```text
AI Research Assistant app
  [Flutter desktop runner]
  backend/
    ai-research-backend[.exe]
    _internal/                 # PyInstaller Python and native dependencies
    ui/index.html              # Original workspace UI loaded by the desktop WebView
    examples/sample.pdf        # Local example input
    python/                    # Standalone CPython used by SearXNG installer
      bin/python3              # macOS/Linux
      python.exe               # Windows
```

In a macOS `.app`, the sidecar folder is placed at `Contents/Resources/backend`. On Windows and Linux it is placed in the Flutter executable's adjacent `backend/` folder. The Flutter process supervisor passes `AI_RESEARCH_ASSISTANT_PYTHON` pointing into this adjacent runtime folder and `AI_RESEARCH_DESKTOP_PARENT_PID` identifying the owning UI process. In addition to Flutter's normal shutdown request, the backend watches its parent and gracefully stops Uvicorn when the desktop process exits or crashes. The packaged backend is bound to `127.0.0.1` only and writes writable data/logs into the per-user application data directory.

## Reproducible pins

- Python dependency locks target Python 3.13 and include hashes for supported distribution files.
- Runtime and development dependencies: `requirements-dev.lock`, generated from `pyproject.toml` and its `dev` extra.
- PyInstaller and its complete platform-aware dependency closure: `requirements-build.lock`, generated from `requirements-build.in`.
- Lock generation: `uv 0.13.12`, using universal resolution so Windows-only and macOS-only dependencies remain guarded by environment markers in the same lock files.
- Editable project build backend: `setuptools==84.2.1` in `pyproject.toml`; it is also pinned in the development lock for `--no-build-isolation` installs.
- Standalone CPython: `3.13.18`, Astral `python-build-standalone` release `20261026`.
- Per-OS/architecture runtime archive names and SHA-256 digests: `packaging/python-runtime.json`.
- Flutter: `3.50.1` stable.
- CI build-host Python: latest available patch in the Python 3.13 series (`actions/setup-python` uses the `3.13` semver selector). This interpreter runs tests and PyInstaller only; the distributable still downloads and verifies the separately pinned CPython `3.13.18` archive for each target OS/architecture.

Regenerate both Python locks from the repository root after changing dependencies:

```bash
python -m pip install uv==0.13.12
uv pip compile --universal --python-version 3.13 --generate-hashes --extra dev --no-emit-package ai-research-tools -o requirements-dev.lock pyproject.toml
uv pip compile --universal --python-version 3.13 --generate-hashes -o requirements-build.lock requirements-build.in
```

The universal locks cover Windows, macOS and Linux markers while resolving the supported Python 3.13 environment. Do not update a dependency range or PyInstaller version without regenerating the corresponding lock and running the clean-environment install checks.

The build script downloads the platform-matched standalone Python archive from the official `astral-sh/python-build-standalone` release, validates its SHA-256 digest before extraction, and verifies that its Python and pip commands run. It safely extracts archive members and materializes only internal symlinks as files/directories; it rejects traversal and links that escape the archive root.

PyInstaller is not a cross-compiler. Build each OS on a native runner or machine: macOS on macOS, Windows on Windows, Linux on Linux. See the PyInstaller platform documentation and Flutter's desktop build guides.

## Local build prerequisites

- Python 3.13.18 for the build environment.
- Install the hash-checked Python runtime, development and packaging dependencies, then install the project in editable mode using the already pinned build backend:

  ```bash
  python -m pip install --upgrade pip==26.3
  python -m pip install --require-hashes -r requirements-dev.lock
  python -m pip install --require-hashes -r requirements-build.lock
  python -m pip install --no-deps --no-build-isolation -e .
  ```

- Flutter 3.50.1 stable and platform build tools.
- macOS: Xcode and CocoaPods as needed by Flutter plugins.
- Windows build machine: Visual Studio 2022 with Desktop development with C++ workload and a Windows SDK. **End-user prerequisites:** the supported Microsoft Visual C++ v14 Redistributable (x64) and Microsoft Edge WebView2 Evergreen Runtime must be installed. Windows 11 normally includes WebView2; Windows 10 1809+ customers may need the official [WebView2 Runtime installer](https://developer.microsoft.com/en-us/microsoft-edge/webview2/). The ZIP does not silently install system prerequisites. See [Microsoft's latest supported downloads](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist).
- Linux build machine: clang, CMake, Ninja, pkg-config, GTK 3 development headers, **WebKitGTK 4.1 development headers (`libwebkit2gtk-4.1-dev`)**, a C++ standard library, `libgles2`, `libgl1-mesa-dri`, `fonts-dejavu-core`, `xvfb` and `xdotool`. Xvfb and xdotool are used only for the headless packaged-app smoke test. **End-user runtime dependencies:** at minimum, the Flutter Linux guide lists `libgtk-3-0`, `libblkid1` and `liblzma5` as common packages; this application also requires the GLESv2 runtime library (`libGLESv2.so.2`, provided by Ubuntu 24.04's `libgles2`) and WebKitGTK 4.1 (`libwebkit2gtk-4.1-0`). PDF report export requires a Unicode-capable system font: DejaVu Sans or Liberation Sans on Linux, or Arial on macOS/Windows. The app reports a clear error if no matching font is installed. Other shared libraries can vary by distribution. Check the Flutter shared library and built executable with `ldd` on the target distro. See [Flutter's Linux deployment guidance](https://docs.flutter.dev/platform-integration/linux/building).

Run the native build on the current OS:

```bash
python scripts/build_desktop.py
```

The build script first creates `dist/packaged-backend`, downloads/verifies the bundled Python runtime, runs a packaged-backend smoke test, builds the Flutter release app, and copies the backend into the app bundle. On Linux it also runs `scripts/smoke_test_linux_desktop.py` under `xvfb-run`: the test checks Flutter shared-library dependencies, launches the real packaged window, waits for the bundled backend health endpoint, closes the window, and verifies that the backend releases its loopback port. The build then creates an archive in `dist/releases/` and runs `scripts/verify_desktop_package.py` against the final archive. The verifier checks the launcher/backend/Python files, executable permissions on macOS/Linux, safe archive member and symlink paths, and the embedded target/Python/PyInstaller metadata. It writes a sibling `.manifest.json` containing the package size and SHA-256 digest.

To build/test only the Python sidecar:

```bash
python scripts/build_backend.py --clean
python scripts/smoke_test_backend.py dist/packaged-backend/backend
```

The `--skip-backend` option on `build_desktop.py` is only for quick Flutter UI iterations with a previously built sidecar; it does not bypass the app bundle's backend or Python-runtime checks.

## Automated native build matrix

`.github/workflows/desktop-build.yml` builds macOS ARM64 and Intel x86_64 on separate native runners, plus Windows x64 and Ubuntu x64. It runs Python tests, Flutter analysis/tests, creates the platform-specific backend and Python bootstrap, smoke-tests the packaged backend, builds the Flutter release bundle, verifies the final archive, and uploads the archive plus its SHA-256 manifest. The workflow uploads artifacts only; it does not publish a release or sign with owner credentials.

## macOS signing and notarization

The local macOS archive is ad-hoc signed after the backend sidecar is copied into the `.app` bundle, and the build verifies the resulting nested code signatures. This is for development/testing only. It is not notarized and is not ready for unrestricted Gatekeeper distribution. The unique bundle identifier `io.github.krish29rj.aiResearchAssistant` is now configured. For public distribution, set `APPLE_SIGNING_IDENTITY` to an installed Developer ID Application identity and `APPLE_NOTARY_PROFILE` to a valid `notarytool` Keychain profile. The build rejects an ad-hoc identity when notarization is requested, signs with the hardened runtime and secure timestamp, submits the package, staples and validates the ticket, then runs a Gatekeeper assessment. Apple credentials and signing identities must never be committed to the repository or workflow source. A Developer ID signature without a notary profile is verified but explicitly reported as not notarized.

The macOS direct-download build is intentionally not App Sandbox-enabled. The backend and desktop shell therefore resolve the same per-user Application Support location, allowing an existing SearXNG component installation to be reused instead of creating a second copy inside a bundle-specific container. Network client/server entitlements remain enabled for the app-owned loopback backend and internet search/installer traffic. This is not a Mac App Store configuration; an App Store build would need App Sandbox plus a separate security-scoped data migration/access design. The current test package remains ad-hoc signed and not notarized.

## Earlier local validation snapshot before the original UI restoration (December 3, 2026)

The current local working tree has been checked on an Apple Silicon Mac:

- Python regression suite after the Issues 11–15 fixes: **391 passed**, with one existing Starlette/httpx deprecation warning.
- Flutter: Dart formatting check passed (**25 Dart files unchanged**), `flutter analyze` reported no issues, and all **25 Flutter tests passed**. This includes the backend process shutdown test and native PDF Library/API/widget flows. The deprecated Material imports were migrated to the current `material_ui` package.
- macOS ARM64: the existing packaged backend was smoke-tested, Flutter rebuilt the release app with the new icon catalog, `lipo` verified the ARM64 launcher, `codesign --verify --deep --strict` passed, and the final ZIP passed `verify_desktop_package.py`. The archive is 103,904,427 bytes and has SHA-256 `145c4c9bff06345b33c7ba072f7289cab86f49d555541a55014b099285063db0`. It remains ad-hoc signed for local testing and is not notarized.
- The packaged backend smoke test verifies that `/` is informational and `/dev` is the explicit legacy browser-QA route. The packaged backend also passed an isolated API end-to-end run covering PDF upload/index/library access and deletion, cached-passage eviction, Offline planning and research with page citations, automatic history, claim verification, Markdown/HTML/PDF exports, settings persistence, invalid-input handling and cleanup.
- Live application-path tests on the Mac completed Offline, Online academic (arXiv/Crossref) and Hybrid research with the installed Ollama model. Hybrid combined local PDF evidence with external academic records. The isolated app-data profile intentionally kept SearXNG disabled for these research-mode runs, so Online used the expected academic-provider fallback in that test profile. A separate fresh-install test of the pinned SearXNG component and a live general-web search is recorded below.
- A headless Chromium run exercised all five browser pages, PDF-library search/selection and the Delete flow (dismiss confirmation preserves the PDF; accepting confirmation removes the card, file and metadata), plan preview, full Offline, Online and Hybrid research runs, history search/open, all three export downloads, settings/toggle/save and About. Online used the expected academic-provider fallback because SearXNG was disabled in the test profile. It reported no uncaught JavaScript errors or HTTP 5xx responses.
- A real macOS parent/child-process test confirmed the backend reports parent supervision, shuts down after its owning parent exits, and releases its loopback port. A separate isolated app-data test confirmed reports, settings and uploaded-PDF metadata remain available after a backend restart.
- The bundled Flutter executable was launched locally and its backend became ready with parent-process supervision enabled.
- In a separate isolated temporary app-data root, the live SearXNG installer downloaded the pinned 6,742,158-byte source archive, created its isolated environment, installed dependencies and passed the SearXNG/Waitress import preflight. The manager reported installation complete and API online. A real `ResearchClient` JSON search returned three web results with no provider errors; one result had a low-quality acknowledgement-style snippet, confirming that result quality still needs filtering. The manager then restarted the service under its own process ownership, stopped that exact child, and verified that port 18888 was closed. No Docker or personal app data was used.
- Issue 11 icon checks verify all macOS catalog dimensions, the Windows multi-resolution ICO frames, Android launcher densities and the Linux runner icon installation/reference. Xcode's compiled `Assets.car` contains the `AppIcon` catalog. The Linux package verifier now requires `bundle/app_icon.png`.
- Issue 14 browser smoke checks in headless Chromium confirmed that cancelling PDF deletion, SearXNG installation, model download or Hybrid research blocks the request; approval sends the expected consent value. Markdown export downloaded successfully and its object URL was released after the download started.
- Issue 15 checks covered scientific Unicode in PDF, unsafe links, empty reports, multi-page pagination and the actual Markdown/HTML/PDF API responses, MIME types and filenames.
- GitHub Actions run #9 on the pre-fix integration commit failed in the shared Flutter test step: all four matrix jobs reported the deprecated Material imports; Windows also exposed the backend shutdown test that did not call `request.close()`. Both causes are fixed locally and the Python/Flutter checks now pass. The workflow must be rerun after these local changes are committed and pushed; platform-specific builds have not yet been rerun.

That earlier ARM64 archive and its validation results were superseded by the original-UI restoration and first-launch setup work recorded in the latest validation section below.

## Latest local validation — original UI restoration and first-launch setup (December 3, 2026)

- The Flutter desktop shell performs first-launch prerequisite checks, then embeds the original product workspace from `ui/index.html` at the backend's same-origin `/dev` route. The visible macOS Release window was checked. Targeted UI behavior fixes, including inline Delete confirmation for Research History and PDF Library, are maintained in this same HTML/JavaScript source. The packaged `/dev` response and the embedded ZIP copy are byte-for-byte identical to the source (100,702 bytes; SHA-256 `ffac842ffd6025856f556ec2b54b544c5f6668fb96b15ca41e4bc45c2624e972`).
- First-launch checks detected the existing Ollama service, reused three installed models and retained the configured preferred `qwen3.5:9b` model. The device compatibility policy flags the 9B model because available memory is below the preferred threshold; the app does not automatically download or replace it. The setup flow detected the existing SearXNG source, private venv and settings, started the service on loopback, and reported it ready. No duplicate SearXNG install or model download occurred. A live generic SearXNG JSON search returned HTTP 200 with 24 results; the Wikidata engine timed out while the remaining results were returned.
- The sandboxed Release build had previously been pointed at a bundle-specific container path, hiding the complete SearXNG install from the earlier Debug app. The direct-download macOS Debug/Profile/Release configurations are now consistently not App Sandbox-enabled, so the app uses the same per-user Application Support folder. This is not an App Store configuration; App Store distribution would need a separate sandbox and security-scoped data migration/access design.
- Local tests: Python **397 passed** with one existing Starlette/httpx deprecation warning; Flutter **32 passed**; `flutter analyze` reported no issues; Dart formatter reported 28 files and zero changes; page JavaScript `node --check` and `git diff --check` passed. The Windows-only installer shutdown regression test uses a platform-native venv and a controlled fake pip module; its focused test passed locally on macOS and still needs validation on the Windows CI runner.
- Latest packaged macOS ARM64 Release build: `dist/releases/AI-Research-Assistant-macos-arm64.zip`, **104,426,701 bytes**, SHA-256 `dc688865b14c5a05112f32497b253b3708fe40de544de97bac7b0fa64e841905`. The package verifier passed with `verified: true`; `codesign --verify --deep --strict` passed. The package is ad-hoc signed and not notarized.
- Public GitHub Actions run #12 for base commit `906c3db` passed both macOS jobs and Linux, but failed Windows at the aforementioned test fixture. The original-UI/WebView changes and local test fix remain uncommitted, so the new WebView integration has not yet passed the native Windows/Linux CI builds. Physical Windows/Linux app installation/runtime validation remains outstanding.
- Native WebView file selection and report-save dialogs compile and are wired; an actual user-driven PDF chooser and report-save click-through has not been performed. The PDF Library Delete action now uses inline Delete → Confirm delete / Cancel controls, avoiding `window.confirm()` in the embedded WebView. Packaged Release end-to-end verified cancellation keeps a PDF, confirmation removes the selected PDF and metadata sidecar, a fresh content request returns 404, and the unrelated PDF remains. The original `n8n_automate_anything_visually_text_copy.pdf` was re-imported from its exact source copy after the app-library data audit; it is visible again with 20 pages and 20 indexed passages. No commit or push was made.

## Remaining release gates

- After the reviewed working tree is published, rerun the native GitHub Actions matrix (macOS ARM64, macOS Intel, Windows x64 and Linux x64). Use its build/test results to identify concrete platform-specific failures; a separate physical test campaign for every operating system is not part of this debugging pass.
- The macOS app now uses the unique bundle identifier `io.github.krish29rj.aiResearchAssistant`; the Flutter scaffold placeholder has been replaced. Change this only if the product identity changes, and keep the identifier consistent across Xcode targets and release metadata.
- Parent-process shutdown and the native macOS window/backend lifecycle have already been exercised locally. Use CI results or a concrete defect report to decide whether an additional platform-specific reproduction is necessary; no separate Windows/Linux manual campaign is required for this pass.
- Isolated backend restart preserved test reports, settings and uploaded-PDF metadata. Still test installer upgrade/uninstall and storage cleanup on clean machines without deleting user research history/models.
- Sign/notarize macOS using the owner's credentials; configure Windows signing if a signed installer is required.
- Decide whether Linux distribution is a `.tar.gz`, `.deb`, AppImage or Flatpak. The initial deliverable is a relocatable Flutter bundle tarball, not a native distro package.
