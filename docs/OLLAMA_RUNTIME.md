# Local Ollama Runtime

## Architecture

The public website never hosts or proxies a cloud AI model. The browser connects to the visitor's loopback-only Python helper, and that helper talks to Ollama on the same computer. Ollama remains a local service; private offline PDFs and research history are not uploaded to a hosted model API.

The web application's Settings page can inspect Ollama, reuse an already-running service, or start/stop only a process that the local helper itself created. It does not silently install or upgrade Ollama, download models, remove models, or modify model files.

## Detection

The local backend checks:

- `ollama` available on the current user's `PATH`;
- common per-platform installation paths;
- an explicit `OLLAMA_EXECUTABLE` override;
- the CLI version using `ollama --version`;
- the local HTTP API at the configured loopback `OLLAMA_HOST` or `OLLAMA_BASE_URL`.

The API endpoint must use `localhost`, `127.0.0.1`, or `::1`. LAN and public addresses are rejected.

The status distinguishes:

- `running`: local Ollama API is responding;
- `installed_not_running`: CLI is installed but API is not responding;
- `installation_required`: neither a local CLI nor a responding local API was detected.

The app also lists installed models and reports whether the currently selected model is available. If Ollama is running but the selected model is missing, the visitor can choose an installed model or explicitly approve a download from Settings.

## Process ownership

If Ollama is already responding, the helper reuses it and does not spawn a duplicate service or claim ownership.

If Ollama is installed but stopped, the visitor can start the local CLI with `ollama serve` from Settings. The child process receives `OLLAMA_HOST=127.0.0.1:11434` (or the configured loopback port), retains other user environment such as `OLLAMA_MODELS`, and writes output to the local `logs/ollama.log` file.

The manager tracks the exact process handle it created. The Stop action and helper shutdown only terminate that owned process. A service started independently by the user, the Ollama desktop application, or a system service is never stopped by this app.

## Installation behavior

When Ollama is missing, the website opens the official download page:

<https://ollama.com/download>

The visitor chooses and runs the installer. The application does not run remote PowerShell, shell scripts, administrator commands, or system-wide installation commands in the background. After installation, the visitor can refresh the status and start/reuse the service.

Current official installation routes include macOS and Windows installers, and Linux installation instructions. Linux system-wide installation can require administrator privileges depending on the chosen route; the app never requests that permission automatically.

## Local API

- `GET /api/runtime/ollama` — inspect install and server state.
- `POST /api/runtime/ollama/start` — reuse an existing service or start `ollama serve` when the CLI exists. No downloads are performed.
- `POST /api/runtime/ollama/stop` — stop only a process created by the local helper.
- `GET /api/runtime/models` — inspect the approved model catalogue and installed models.
- `POST /api/runtime/models/pull` — start an allowlisted model download only after explicit visitor approval.

The backend's FastAPI lifespan cleanup invokes `OllamaRuntimeManager.shutdown()`. It is safe when no helper-owned process exists.

## Verification and limitations

The test suite covers platform path detection, local-host validation, existing-service reuse, missing-installation handling, `ollama serve` child creation, stop ownership, helper shutdown behavior, model download approval and API endpoints.

The current development machine is macOS Apple Silicon. Windows and Linux physical-machine validation is still required before claiming release support on those platforms.
