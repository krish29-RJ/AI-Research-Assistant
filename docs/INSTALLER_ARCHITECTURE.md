# Phase 4A — Local Backend Process and Application Data

## Scope

Phase 4A makes the Flutter desktop application start and supervise its own local Python backend. Ollama, model downloads, and local SearXNG are handled by separate user-approved runtime phases.

## Process startup

The desktop application starts `BackendProcessService` before showing the existing research screen.

1. Select an unused TCP port from the OS and bind the backend only to `127.0.0.1`.
2. Resolve the backend executable in this order:
   - `AI_RESEARCH_BACKEND_EXECUTABLE` when explicitly configured.
   - A bundled `ai-research-backend` sidecar in the platform-specific bundle locations.
   - During development only, the repository's `.venv` Python plus `python -m runtime.backend_entry`.
3. Pass `AI_RESEARCH_ASSISTANT_DATA_DIR`, `AI_RESEARCH_BACKEND_HOST`, and `AI_RESEARCH_BACKEND_PORT` to the child process.
4. Capture stdout/stderr in the local `logs/backend.log` file.
5. Poll `GET /api/runtime/health` until the local backend is ready, or show a recoverable startup error.
6. Give the Flutter UI an `ApiService` configured for the selected loopback port.
7. When the app is closed, send SIGTERM and then force-stop only if the child does not exit after the grace period.

The process supervisor uses a separate liveness route that does not wait for Ollama. This prevents an offline/missing model runtime from being mistaken for a backend startup failure.

## Executable resolution

Packaged backend sidecar locations currently searched:

- `backend/ai-research-backend[.exe]` next to the desktop executable.
- macOS: `../Resources/backend/ai-research-backend`.
- Linux: `../lib/ai-research-assistant/backend/ai-research-backend`.

The Windows filename receives the `.exe` suffix. Phase 4E now places the backend sidecar and standalone Python bootstrap into the native application bundle at build time. Phase 4F adds a post-archive verifier for the final bundle layout and embedded platform metadata.

## Data directory policy

`AI_RESEARCH_ASSISTANT_DATA_DIR` is the explicit source of truth for writable local data. The Flutter process supervisor supplies a folder under `path_provider`'s application-support directory, with an `AIResearchAssistant` subdirectory.

- Development without an override continues using the existing repository `data/` folder. No existing PDF, upload, export, or SQLite database is moved or deleted.
- Packaged/frozen Python backend builds use the per-user directory selected by `research_tools.paths` when no override is set: `%LOCALAPPDATA%/AI Research Assistant` on Windows, `~/Library/Application Support/AI Research Assistant` on macOS, or `$XDG_DATA_HOME/AI Research Assistant` (default `~/.local/share/AI Research Assistant`) on Linux.
- Logs are stored in `logs/backend.log` under the selected data directory.
- `RESEARCH_HISTORY_DB` remains a more specific optional override for the SQLite history database.

The current Flutter-launched process always receives `AI_RESEARCH_ASSISTANT_DATA_DIR`, so the Flutter and Python components use exactly the same directory.

## Local-only networking

The managed API binds to `127.0.0.1` only. The backend runtime entry point rejects `0.0.0.0`, LAN addresses, and public hostnames. The selected port is dynamically allocated and is passed to Flutter; port 8000 is no longer required by the managed desktop startup path.

`GET /api/runtime/health` is a lightweight readiness endpoint. The existing `/api/health` remains the full health check and may inspect local Ollama availability.

## Verification

- Python tests cover per-platform path selection, explicit data overrides, local-host enforcement, port validation, and runtime environment settings.
- A Flutter integration test launches the actual development backend child process, checks the liveness endpoint, verifies that the SQLite database is created in the app-data folder, stops the child process, and checks that the port is closed.
- macOS debug build is the native build check for this phase. Windows/Linux physical machine validation remains outstanding.

## Phase 4B — Ollama lifecycle

See [`OLLAMA_RUNTIME.md`](OLLAMA_RUNTIME.md). The backend now detects/reuses Ollama and can start/stop only an `ollama serve` child process it owns. Missing installations are directed to the official Ollama download page; installers and privileged scripts are not executed silently.

## Phase 4C — Local model downloads

See [`OLLAMA_MODEL_DOWNLOADS.md`](OLLAMA_MODEL_DOWNLOADS.md). The app now exposes an allowlisted Qwen model catalogue, checks current RAM and best-known Ollama model-store disk space, requires explicit approval before each pull, displays Ollama's streamed per-layer progress, supports cancellation/resume, and verifies the final Ollama SHA-256 status/digest. It does not delete or replace models.

## Phase 4D — Local SearXNG search service

See [`SEARXNG_LOCAL_RUNTIME.md`](SEARXNG_LOCAL_RUNTIME.md). The app can explicitly install a pinned SearXNG source revision into a private per-user Python environment, write loopback-only settings with JSON search enabled, and start/stop only its own local service. The research client's default general-web provider now calls that user's local `127.0.0.1` SearXNG endpoint. Missing SearXNG does not block offline PDF analysis or scholarly retrieval.

The native Waitress server route is experimental: SearXNG upstream currently documents Granian as officially supported only in its installation container. Docker is not an end-user requirement for this app, so physical Windows/Linux testing remains a release gate rather than a claimed support guarantee.

## Native OS runtime prerequisites

- Windows x64: the user must install the supported Microsoft Visual C++ v14 Redistributable (x64) before launching the ZIP-contained app. We do not silently install system prerequisites.
- Linux x64: the host must provide GTK 3 and the system shared libraries required by the Flutter bundle. On Ubuntu, `libgtk-3-0`, `libblkid1`, and `liblzma5` are common prerequisites; inspect the built executable with `ldd` for the full dependency list on a target distribution.
- macOS: the app-side Flutter launcher is thinned to the same native CPU architecture as its bundled backend and Python bootstrap.

## Still outstanding

- Run the full Windows and Linux native build workflows and manually exercise their resulting archives.
- Verify backend, Ollama, and SearXNG process/download startup and shutdown on physical Windows and Linux machines.
- Test local SearXNG dependency installation and external search-engine behavior on Windows/Linux/ARM64, and decide whether the experimental Waitress route is acceptable for those releases.
- Add process crash/restart policy and a user-visible log viewer if needed.
