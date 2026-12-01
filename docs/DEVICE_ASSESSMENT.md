# Local Device Assessment

## Purpose

The device assessment runs before model downloads. Its first stage is part of the Flutter desktop application and does not require the Python backend, Ollama, SearXNG, or an internet connection. A second stage runs in the local Python backend and can inspect Ollama after it is installed.

All hardware collection and Ollama inspection are local to the computer. The Ollama probe accepts only `localhost`, `127.0.0.1`, or `::1` and does not contact a hosted model service.

## Stages

### Stage A — Flutter scan

`flutter_ui/lib/services/device_assessment_service.dart` reads the operating system, architecture, CPU model, logical processor count, total RAM, available RAM, and free disk space. It performs command-based OS queries in a background isolate so a slow Windows PowerShell/CIM query does not block the UI. On macOS, available RAM is estimated from free, inactive, speculative, and purgeable `vm_stat` pages; this avoids treating only completely unused pages as available. The scan reports a preliminary model candidate, not a final compatibility guarantee.

The device page is available from the memory icon in the research app bar.

### Stage B — Python backend scan

`core/device_assessment/` uses `psutil` for RAM, CPU and disk readings, detects GPU details on a best-effort basis, and checks the local Ollama API for its version, installed models, model metadata, and currently loaded models. A failed GPU check does not disable CPU-based use.

The Ollama probe uses read-only endpoints (`/api/version`, `/api/tags`, `/api/show`, `/api/ps`). It does not pull, load, or unload a model.

## Hardware profiles

| Profile | Total physical RAM | Intended starting point |
|---|---:|---|
| Below minimum | Below 4 GB | Limited functionality; full local AI is not recommended |
| Plan 1 — Ultra Low | 4 GB to below 8 GB | Experimental, smallest model, sequential workloads |
| Plan 2 — Entry | 8 GB to below 16 GB | Small model, short context, sequential workloads |
| Plan 3 — Standard | 16 GB to below 32 GB | Recommended starting profile |
| Plan 4 — High Performance | 32 GB or more | Larger candidates after benchmarking |

Model candidates are filtered using both currently available RAM and free disk. The initial Qwen 3.5 catalogue is a conservative heuristic, not a promise that a model will run at a useful speed. Quantization, context length, CPU/GPU acceleration, memory pressure, and the Ollama runner affect actual performance.

The reported runtime policy contains suggested Ollama context limits, local job limits, SearXNG thread counts, and page-fetch limits. These are recommendations only; they are not yet applied to Ollama or SearXNG processes.

## API

- `GET /api/device-assessment` — returns local hardware, compatibility, Ollama status, model candidates, and suggested runtime limits.
- `POST /api/device-assessment/benchmark` — runs a short generation benchmark on an exact model name that is already installed. It never downloads a model. Calling this endpoint can cause Ollama to load that installed model into memory temporarily, so the user should run it only when enough memory is available.

Example request:

```json
{
  "model": "qwen3.5:2b",
  "num_predict": 32
}
```

`num_predict` is limited to 8–64 tokens. The benchmark reports generated tokens, elapsed time, load time, and tokens per second.

## Verification status

The current implementation has been exercised on an Apple M4 MacBook Pro. Windows and Linux support is implemented using their local OS mechanisms but has not yet been verified on physical Windows/Linux machines. Run the same tests and perform native installer/runtime checks on those systems before declaring them supported releases.
