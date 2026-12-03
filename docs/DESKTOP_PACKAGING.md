# Desktop Packaging and Cross-platform Release Hardening

## Distribution architecture

The desktop application contains three app-owned local pieces:

1. Flutter native desktop UI.
2. A frozen PyInstaller one-folder FastAPI backend sidecar.
3. A standalone CPython 3.13.18 bootstrap runtime used only when the user explicitly installs local SearXNG and its private dependencies.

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
    ui/index.html              # Optional local API landing page
    examples/sample.pdf        # Local example input
    python/                    # Standalone CPython used by SearXNG installer
      bin/python3              # macOS/Linux
      python.exe               # Windows
```

In a macOS `.app`, the sidecar folder is placed at `Contents/Resources/backend`. On Windows and Linux it is placed in the Flutter executable's adjacent `backend/` folder. The Flutter process supervisor passes `AI_RESEARCH_ASSISTANT_PYTHON` pointing into this adjacent runtime folder and `AI_RESEARCH_DESKTOP_PARENT_PID` identifying the owning UI process. In addition to Flutter's normal shutdown request, the backend watches its parent and gracefully stops Uvicorn when the desktop process exits or crashes. The packaged backend is bound to `127.0.0.1` only and writes writable data/logs into the per-user application data directory.

## Reproducible pins

- PyInstaller: `6.22.3` (`requirements-build.lock`)
- Standalone CPython: `3.13.18`, Astral `python-build-standalone` release `20261026`
- Per-OS/architecture runtime archive names and SHA-256 digests: `packaging/python-runtime.json`
- Flutter: `3.50.1` stable
- Python runtime dependencies: `pyproject.toml`
- CI build-host Python: latest available patch in the Python 3.13 series (`actions/setup-python` uses the `3.13` semver selector). This interpreter runs tests and PyInstaller only; the distributable still downloads and verifies the separately pinned CPython `3.13.18` archive for each target OS/architecture.

The build script downloads the platform-matched standalone Python archive from the official `astral-sh/python-build-standalone` release, validates its SHA-256 digest before extraction, and verifies that its Python and pip commands run. It safely extracts archive members and materializes only internal symlinks as files/directories; it rejects traversal and links that escape the archive root.

PyInstaller is not a cross-compiler. Build each OS on a native runner or machine: macOS on macOS, Windows on Windows, Linux on Linux. See the PyInstaller platform documentation and Flutter's desktop build guides.

## Local build prerequisites

- Python 3.13.18 for the build environment.
- Install project runtime dependencies and PyInstaller:

  ```bash
  python -m pip install -e '.[dev]'
  python -m pip install -r requirements-build.lock
  ```

- Flutter 3.50.1 stable and platform build tools.
- macOS: Xcode and CocoaPods as needed by Flutter plugins.
- Windows build machine: Visual Studio 2022 with Desktop development with C++ workload and a Windows SDK. **End-user prerequisite:** the supported Microsoft Visual C++ v14 Redistributable (x64) must be installed. The ZIP does not silently install system prerequisites. See [Microsoft's latest supported downloads](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist).
- Linux build machine: clang, CMake, Ninja, pkg-config, GTK 3 development headers and a C++ standard library. **End-user runtime dependencies:** at minimum, the Flutter Linux guide lists `libgtk-3-0`, `libblkid1` and `liblzma5` as common packages; other shared libraries can vary by distribution. Check the built executable with `ldd` on the target distro. See [Flutter's Linux deployment guidance](https://docs.flutter.dev/platform-integration/linux/building).

Run the native build on the current OS:

```bash
python scripts/build_desktop.py
```

The build script first creates `dist/packaged-backend`, downloads/verifies the bundled Python runtime, runs a packaged-backend smoke test, builds the Flutter release app, copies the backend into the app bundle, and creates an archive in `dist/releases/`. It then runs `scripts/verify_desktop_package.py` against the final archive. The verifier checks the launcher/backend/Python files, executable permissions on macOS/Linux, safe archive member and symlink paths, and the embedded target/Python/PyInstaller metadata. It writes a sibling `.manifest.json` containing the package size and SHA-256 digest.

To build/test only the Python sidecar:

```bash
python scripts/build_backend.py --clean
python scripts/smoke_test_backend.py dist/packaged-backend/backend
```

The `--skip-backend` option on `build_desktop.py` is only for quick Flutter UI iterations with a previously built sidecar; it does not bypass the app bundle's backend or Python-runtime checks.

## Automated native build matrix

`.github/workflows/desktop-build.yml` builds macOS ARM64 and Intel x86_64 on separate native runners, plus Windows x64 and Ubuntu x64. It runs Python tests, Flutter analysis/tests, creates the platform-specific backend and Python bootstrap, smoke-tests the packaged backend, builds the Flutter release bundle, verifies the final archive, and uploads the archive plus its SHA-256 manifest. The workflow uploads artifacts only; it does not publish a release or sign with owner credentials.

## macOS signing and notarization

The local macOS archive defaults to ad-hoc signing (`-`) when no Developer ID certificate is configured. To produce a signed and notarized public release, configure an Apple Developer ID Application identity and `notarytool` keychain profile:

```bash
export APPLE_SIGNING_IDENTITY="Developer ID Application: Your Name (TEAMID)"
export APPLE_NOTARY_PROFILE="AC_NOTARY"
python scripts/build_desktop.py --platform macos
```

`build_desktop.py` enables hardened runtime (`--options runtime --timestamp`) when a Developer ID identity is set, submits the archive with `xcrun notarytool submit --wait`, staples the ticket to the `.app`, and re-archives the stapled bundle. Apple credentials and signing identities must never be committed to the repository or workflow source.

The current release entitlements enable the sandbox plus network client/server access for the app-owned loopback backend and internet search/installer traffic. Validate those entitlements with the actual distribution signature before release.

## Remaining release gates

- Push the reviewed changes and run the native Windows, Linux, and Intel macOS CI jobs; then download and manually exercise those artifacts. This Apple Silicon Mac session cannot execute Windows, Linux, or native Intel binaries.
- Confirm the Windows end-user Visual C++ Redistributable prerequisite and Linux GTK/system-library dependencies on clean target machines.
- Bundle identifiers have been updated from `com.example.*` to `io.github.krish29rj.*` across macOS, Linux, Windows, and Android configurations.
- Exercise parent-process shutdown on each native OS to confirm that the backend exits when the UI is closed or crashes.
- Test model/Ollama startup and SearXNG install/search on actual Windows and Linux devices.
- Test upgrade, data preservation, process shutdown, package uninstall behavior, and storage cleanup without deleting user research history/models.
- Sign/notarize macOS using the owner's credentials; configure Windows signing if a signed installer is required.
- Decide whether Linux distribution is a `.tar.gz`, `.deb`, AppImage or Flatpak. The initial deliverable is a relocatable Flutter bundle tarball, not a native distro package.
