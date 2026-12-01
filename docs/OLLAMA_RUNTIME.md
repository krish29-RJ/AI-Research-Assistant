# Phase 4B — Ollama Runtime Management

## Scope

The desktop application detects, reuses, and optionally starts/stops a local Ollama server. It does not silently install Ollama, update it, download models, remove models, change model files, or expose Ollama outside the local computer.

## Detection

The Python backend checks:

- `ollama` available on the current user's `PATH`;
- common per-platform installation paths;
- an explicit `OLLAMA_EXECUTABLE` override;
- the CLI version using `ollama --version`;
- the local HTTP API at the configured loopback `OLLAMA_HOST` or `OLLAMA_BASE_URL`.

The API endpoint must use `localhost`, `127.0.0.1`, or `::1`. LAN and public addresses are rejected for this desktop runtime manager.

The status returned to Flutter distinguishes:

- `running`: local Ollama API is responding;
- `installed_not_running`: CLI is installed but API is not responding;
- `installation_required`: neither a local CLI nor a responding local API was detected.

## Process ownership

If Ollama is already responding, the application reuses it. It does not spawn a duplicate service and does not claim ownership.

If Ollama is installed but stopped, the app can start the local CLI with `ollama serve`. The child process receives `OLLAMA_HOST=127.0.0.1:11434` (or the configured loopback port), retains other user environment such as `OLLAMA_MODELS`, and writes output to the local `logs/ollama.log` file.

The manager tracks the exact process handle it created. The Stop action and backend shutdown only terminate that owned process. A service started independently by the user, the Ollama desktop application, or a system service is never stopped by this app.

## Installation behavior

When Ollama is missing, Flutter opens the official download page:

<https://ollama.com/download>

The user chooses and runs the installer. The application does not run remote PowerShell, shell scripts, administrator commands, or system-wide installation commands in the background. After installation, the user can refresh the status and start/reuse the service.

Current official installation routes are listed on Ollama's download page: macOS and Windows installers, and the Linux installation script/manual instructions. Linux system-wide installation can require administrator privileges depending on the chosen route; that permission is not requested automatically by this app.

## Local API

- `GET /api/runtime/ollama` — inspect install and server state.
- `POST /api/runtime/ollama/start` — reuse an existing service or start `ollama serve` when the CLI exists. No downloads are performed.
- `POST /api/runtime/ollama/stop` — stop only a process created by this app; independently running services remain untouched.

The backend application's FastAPI lifespan cleanup invokes `OllamaRuntimeManager.shutdown()`. It is safe when no app-owned process exists.

## Verification

The test suite covers platform path detection, local-host validation, existing-service reuse, missing-installation handling, `ollama serve` child creation, stop ownership, backend shutdown behavior, and API endpoints. The current Mac is also checked against its real Ollama installation and local API without stopping or restarting it.

Windows and Linux physical machine validation is still required before claiming release support on those platforms.

## Not included in Phase 4B

- model pull/download, progress, resume, digest checks, or cleanup (Phase 4C);
- automatic Ollama upgrades;
- systemd service installation or modification;
- macOS login-item changes;
- Windows startup-task or registry changes;
- GPU driver installation.
