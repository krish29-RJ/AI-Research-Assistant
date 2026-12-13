# Phase 4C — Local Ollama Model Downloads

## Scope

This phase adds an explicit, local model-download workflow. The application never downloads model blobs itself: it asks the already-installed local Ollama service to pull an allowlisted model. The model store remains Ollama's local model directory.

No model is downloaded automatically when the device screen opens or when the catalogue is refreshed. A download begins only after the user selects a model, reviews its approximate size, disk/RAM requirements and storage location, and presses **Approve download**.

## Supported initial catalogue

The initial application catalogue uses current Qwen 3.5 Ollama tags:

| Tag | Approximate download | Minimum free RAM heuristic | Minimum free disk heuristic |
|---|---:|---:|---:|
| `qwen3.5:0.8b` | 1.2–1.3 GB | 1.8 GB | 4 GB |
| `qwen3.5:2b` | 2.7–3.1 GB | 4.5 GB | 6 GB |
| `qwen3.5:4b` | 3.3–4.0 GB | 7 GB | 7 GB |
| `qwen3.5:9b` | 6.6–7.6 GB | 12 GB | 10 GB |

The download ranges are catalogue estimates. The exact bytes depend on the resolved Ollama manifest and its layers. Memory and disk thresholds are conservative application heuristics rather than vendor guarantees. Current eligibility is checked again when the pull request starts; the user must still benchmark the installed model before relying on it.

The allowlist is intentional: only known model tags are accepted by the download API. Custom or arbitrary model names are not passed through to Ollama.

## Storage and preflight checks

The manager checks the current available RAM and profile, as well as free disk space on the best-known Ollama model-storage volume, immediately before starting a pull. The storage location is resolved from `OLLAMA_MODELS` when set, otherwise the current user's default `~/.ollama/models` directory.

For an independently managed Linux/system service that stores models under a different service account or custom location, the app cannot discover that service's internal environment through Ollama's public API. Configure the matching `OLLAMA_MODELS` path for an accurate preflight check; otherwise the displayed storage path is a best-effort per-user default.

An installed exact tag is reused and is never downloaded a second time. The process never deletes existing models.

## Download flow

1. `GET /api/runtime/models` reads installed model tags and returns the catalogue, storage path, free disk, available memory and profile eligibility.
2. The user chooses a model from the device-eligible recommendations.
3. The web Settings page displays an approval dialog with estimated download size, minimum RAM/disk requirements, available storage and privacy details.
4. After the user approves, `POST /api/runtime/models/pull` validates the exact allowlisted tag, approval flag, installed status, current available RAM and disk space.
5. The local Ollama API `POST /api/pull` streams progress events. The app reports the **current layer's** completed bytes and percentage. Ollama reports layers independently; that percentage is not presented as a precise whole-model percentage.
6. On success, the manager checks `/api/tags` for the exact installed model and its SHA-256 digest. It reports verified only when the stream contained Ollama's `verifying sha256 digest` status and the final local tag record contains a valid `sha256:` digest.

## Cancellation and resume

- `POST /api/runtime/models/pull/{job_id}/cancel` closes the local pull response and marks the job as paused/cancelled.
- Ollama's pull API documents that cancelled pulls resume downloaded layers on a subsequent pull request for the same model. The user can approve the same model again to resume.
- Only one application-managed model pull is allowed at a time.
- If the app/backend exits during a download, its lifespan cleanup requests cancellation; Ollama retains resumable downloaded layers.
- Download job progress is held in backend memory. After an application restart, the old progress screen is not restored, but the user can re-request the same model and Ollama resumes any retained layers.

## API

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/runtime/models` | Catalogue, installed tags, storage and RAM/disk eligibility |
| POST | `/api/runtime/models/pull` | Start a pull; JSON body must include `model` and `approved: true` |
| GET | `/api/runtime/models/pull/current` | Current or most recent in-memory job |
| GET | `/api/runtime/models/pull/{job_id}` | Progress and result for one job |
| POST | `/api/runtime/models/pull/{job_id}/cancel` | Cancel/pause one active job |

These routes call only the local Ollama loopback API. Model bytes are fetched by Ollama from the Ollama library; no hosted application backend receives private PDFs or research history.

## Integrity boundary

Ollama itself verifies the downloaded layer SHA-256 digest and emits the `verifying sha256 digest` pull status. The app waits for this status, then checks that the model appears in `/api/tags` with a valid final `sha256:` digest. The app does not re-download model blobs or independently re-hash every file; its verification result means **verified by the local Ollama runtime**.

## Verification and release limits

The test suite uses fake local Ollama API streams and verifies approval gating, allowlist validation, installed-model reuse, RAM/disk preflight, progress parsing, SHA verification, cancellation, resume, and API/UI behavior. The live Mac test only lists existing models and storage information; it does not invoke `/api/pull`.

Windows and Linux physical-machine download/cancel/resume verification remains required before release support is claimed on those platforms.
