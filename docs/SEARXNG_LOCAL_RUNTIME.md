# Local SearXNG Runtime and Search Provider

## Architecture

SearXNG is a per-visitor local search component. It runs on the same computer as the Python local helper, Ollama, research history and private PDFs. The public website is hosted on Vercel, but it connects to the visitor's local SearXNG through the loopback-only helper. No hosted/shared SearXNG endpoint is used.

Online search requires an internet connection: local SearXNG sends the search query to external search engines from the visitor's computer. Engine availability, rate limits, bot protection, network access and result quality depend on those upstream services. Search snippets are not full-page extraction and are not peer-review evidence.

Hybrid Mode does not use SearXNG. It sends search terms from the research question and, when needed, a short topic extracted from the uploaded PDF to arXiv and Crossref only after explicit per-run approval. The PDF file, full text and local evidence passages are not sent to those academic providers. Use Offline Mode when no document-derived information should leave the computer.

## Pinned component and local installation

The installer targets this pinned upstream revision:

- SearXNG: `2026.11.30+ac80ddb`
- Git commit: `ac80ddb032691c723bdf0ecb4ab71848036a6cb7`
- Waitress: `3.0.2` (experimental native WSGI host)

From the website's Settings page, the visitor can choose **Install SearXNG locally** and approve the installation. The local helper downloads the pinned source archive, extracts it into a staging directory, creates an isolated Python environment, installs the upstream pinned Python requirements (excluding Granian) plus pinned Waitress, imports SearXNG and Waitress for a preflight check, and then promotes the component into the local data folder.

The installer rejects path traversal, absolute paths, unsupported hard links, devices and links escaping the extraction directory. It does not modify system Python packages, use Docker, run `sudo`, register a system service, or change OS startup/login configuration.

Python 3.10–3.13 is the intended runtime range for this pinned source/dependency set. Python 3.13 is used by the checked-in development lock. `AI_RESEARCH_ASSISTANT_PYTHON` or `SEARXNG_BOOTSTRAP_PYTHON` can select a compatible local interpreter when required.

## Local paths

By default, the source helper stores component files in the local repository data folder. Visitors can set `AI_RESEARCH_ASSISTANT_DATA_DIR` to use another private local data directory.

```text
data/
  components/searxng/
    source/       # pinned SearXNG source
    venv/         # isolated Python packages and Waitress
    config/
      settings.yml
  logs/
    searxng.log
    searxng-install.log
```

The installer does not overwrite a pre-existing `source`, `venv`, or `settings.yml`. A partial installation is reported for inspection rather than silently erased or replaced. Logs contain local startup and dependency-installation diagnostics; review them before retrying a failed setup.

## Local-only settings

The helper generates a private `settings.yml` with:

- bind address `127.0.0.1` and the configured local port (default `18888`)
- JSON and HTML search formats enabled
- `public_instance: false`
- `limiter: false` for this single-user loopback service
- a generated per-install 256-bit secret key
- `valkey.url: false`
- SearXNG debug mode disabled
- `image_proxy: false`

JSON is required because the research adapter calls `GET /search` with `format=json`.

## Runtime lifecycle

The local helper's FastAPI lifespan starts SearXNG only when it detects that a compatible local installation already exists and the saved preference enables it. It does not download/install SearXNG on helper startup. If SearXNG is missing or unavailable, offline PDF analysis and scholarly arXiv/Crossref retrieval remain usable.

The manager:

1. probes the local root page and verifies that it is a SearXNG HTML page;
2. reuses an independently running local SearXNG rather than creating a duplicate;
3. checks that the requested loopback port is free before starting its own Waitress process;
4. starts Waitress with the local source/config environment and writes logs to the local data directory;
5. stops only the exact child process created by this manager.

The website Settings page can inspect status, explicitly approve installation, start the local process, stop the process only when this helper owns it, and view the install stage. Installation progress is held in backend memory; after a helper restart, a completed installation is re-detected from disk.

## Research adapter

`ResearchClient.providers["web"]` defaults to `SearXNGProvider`. It validates that the endpoint is plain HTTP on loopback, requests `/search` with a bounded result count, parses JSON results, and maps title, URL, optional publication date and snippet into the shared `Paper(source="web")` structure.

`SEARXNG_BASE_URL` can select a different loopback port. Remote HTTP, HTTPS, LAN and public hostnames are rejected by provider/runtime validation. The legacy Tavily provider adapter remains in source for compatibility/tests but is not the default provider and no API key is required for the local SearXNG path.

## API

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/runtime/searxng` | Read installation and runtime state |
| POST | `/api/runtime/searxng/install` | Start the installer; body must contain `{"approved": true}` |
| POST | `/api/runtime/searxng/start` | Reuse or start the local service |
| POST | `/api/runtime/searxng/stop` | Stop only the helper-owned service process |

`GET /api/health` reports `web_search_provider: local_searxng` and marks web search available only when the local service answers its health probe.

## Support and release limitations

**The native Waitress hosting route is experimental, not an upstream-certified deployment method.** Current SearXNG documentation describes Granian as officially supported only for its installation container. The traditional native deployment guide is written around Linux package managers, uWSGI and system-level setup; the documented installation container uses Docker or Podman.

This application intentionally avoids Docker as an end-user requirement and does not silently substitute a hosted service. It therefore uses Waitress as an experimental no-admin native route and must not claim official SearXNG cross-platform support from this code alone.

Historical macOS Apple Silicon verification recorded a successful install of the pinned 6,742,158-byte source archive into an isolated temporary data directory, private virtual environment creation, dependency installation, import preflight, homepage HTTP 200, and a real JSON search returning three results. That historical test did not use the visitor's normal application-data directory.

In the December 7, 2026 web-conversion audit, SearXNG was not installed in the isolated helper data directory. Its status detection was tested, but a fresh install and live search were not completed in that run. The install action was left untouched rather than bypassing the explicit installation safety gate.

Still required before claiming broad platform support:

- physical Windows or Linux startup, pip installation, search, shutdown, and upgrade/recovery;
- Python and dependency wheel availability on all target architectures, particularly Windows ARM64 and Linux ARM64;
- further evaluation of whether Waitress is appropriate for a public release on every target OS.

### Secure download certificates

The installer keeps HTTPS certificate verification enabled. It uses an explicitly configured `SSL_CERT_FILE`/`PIP_CERT` bundle when supplied, otherwise the maintained `certifi` CA bundle. The installer never disables TLS verification or changes system-wide certificate settings.

### Installer shutdown and completion states

The installer runs in a managed non-daemon thread. Helper shutdown requests cancellation, terminates any active installer subprocess, waits for the installer to clean up staged files, and then stops only the SearXNG service owned by this helper. Component promotion is transactional: if a later promotion step fails, only paths created by that installation attempt are removed. Existing visitor files are not overwritten or deleted.

Installation and service startup are reported separately. `completed` means the component is installed and the service started; `service_start_failed` means the component is installed but its service did not start; `installed_not_started` means shutdown skipped service startup after installation completed.
