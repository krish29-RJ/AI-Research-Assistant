# Phase 4D — Local SearXNG Runtime and Search Provider

## Architecture promise

SearXNG is a per-user desktop component. It runs on the same computer as the Flutter app, Python backend, Ollama model runtime, research history and private PDFs. The app accepts only a local HTTP loopback address (`localhost`, `127.0.0.1` or `::1`). It does not connect to a hosted/shared SearXNG service, bind SearXNG to a LAN/public interface, use a cloud application backend, or send private PDF files or research-history records to a search provider.

Online search still requires an internet connection: SearXNG sends the search query to external search engines from the user's computer. In Hybrid Mode, that query can be derived from an uploaded PDF's topic, so terms from the document may appear in the external query even though the PDF file itself remains local. Avoid online search for sensitive document phrases; use Offline mode when no external query should be made. Engine availability, rate limits, bot protection, network access and result quality depend on upstream services. Search result snippets are not full-page extraction and are not peer-review evidence.

## Pinned component and local installation

The installer targets this pinned upstream revision:

- SearXNG: `2026.11.30+ac80ddb`
- Git commit: `ac80ddb032691c723bdf0ecb4ab71848036a6cb7`
- Waitress: `3.0.2` (experimental native WSGI host)

After the user selects **Install SearXNG locally** and approves the confirmation dialog, the backend downloads the pinned source archive, extracts it into a staging directory, creates an isolated Python environment, installs the upstream pinned Python requirements (excluding Granian) plus pinned Waitress, imports SearXNG and Waitress for a preflight check, and then promotes the component into its per-user component folder. Safe in-archive symlink targets are materialized as ordinary copies during extraction, avoiding Windows symlink privilege requirements. The installer rejects path traversal, absolute paths, unsupported hard links, devices and links escaping the extraction directory. It does not modify system Python packages, use Docker, run `sudo`, register a system service, or change OS startup/login configuration.

Python 3.10–3.13 is the intended runtime range for this pinned source/dependency set. In a packaged build, configure `AI_RESEARCH_ASSISTANT_PYTHON` (or `SEARXNG_BOOTSTRAP_PYTHON`) to the bundled compatible interpreter. A packaged backend must include this bootstrap runtime before SearXNG installation is considered self-contained. A system Python fallback is used only when no bundled interpreter is configured; the app reports an error when no suitable runtime is found.

## Paths

The default component folder is under the app's selected writable data directory:

```text
AI Research Assistant/
  components/searxng/
    source/       # pinned SearXNG source
    venv/         # isolated Python packages and Waitress
    config/
      settings.yml
  logs/
    searxng.log
    searxng-install.log
```

Development uses the existing repository `data/` directory unless `AI_RESEARCH_ASSISTANT_DATA_DIR` is set. Packaged builds use the per-user application data directory already documented in `INSTALLER_ARCHITECTURE.md`.

The installer does not overwrite a pre-existing `source`, `venv`, or `settings.yml`. A partial installation is reported for inspection rather than silently erased or replaced. Logs contain local startup and dependency-installation diagnostics; review them before retrying a failed setup.

## Local-only settings

The app generates a private `settings.yml` with:

- bind address `127.0.0.1` and the configured local port (default `18888`)
- JSON and HTML search formats enabled
- `public_instance: false`
- `limiter: false` for this single-user loopback service
- a generated per-install 256-bit secret key
- `valkey.url: false`
- SearXNG debug mode disabled

JSON is required because the research adapter calls `GET /search` with `format=json`. When SearXNG's JSON format is disabled, it does not return the expected JSON result payload.

The setting `image_proxy: false` avoids turning this local search service into an image proxy. A public/LAN deployment is outside the application architecture.

## Runtime lifecycle

The backend's FastAPI lifespan starts SearXNG only when it detects that a compatible local installation already exists. It does not download/install SearXNG on application startup. If SearXNG is missing or unavailable, offline PDF analysis and scholarly arXiv/Crossref retrieval remain usable.

The manager:

1. probes the local root page and verifies that it is a SearXNG HTML page;
2. reuses an independently running local SearXNG rather than creating a duplicate;
3. checks that the requested loopback port is free before starting its own Waitress process;
4. starts Waitress with the local source/config environment and writes logs to the app data directory;
5. stops only the exact child process created by this manager.

The UI can inspect status, explicitly approve installation, start the local process, stop the process only when this app owns it, and view the install stage. Installation progress is held in backend memory; after an app/backend restart, a completed installation is re-detected from disk.

## Research adapter

`ResearchClient.providers["web"]` now defaults to `SearXNGProvider`. It validates that the endpoint is plain HTTP on loopback, requests `/search` with a bounded result count, parses the JSON results, and maps the title, URL, optional publication date and snippet into the shared `Paper(source="web")` structure.

`SEARXNG_BASE_URL` can select a different loopback port. Remote HTTP, HTTPS, LAN and public hostnames are rejected by the provider/runtime validation. The legacy `TavilyProvider` class remains in the source for compatibility/tests but is not the default provider and no API key is required for the local SearXNG path.

## API

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/runtime/searxng` | Read installation and runtime state |
| POST | `/api/runtime/searxng/install` | Start the installer; body must contain `{"approved": true}` |
| POST | `/api/runtime/searxng/start` | Reuse or start the local service |
| POST | `/api/runtime/searxng/stop` | Stop only the app-owned service process |

`GET /api/health` reports `web_search_provider: local_searxng` and marks web search available only when the local service answers its health probe.

## Support and release limitations

**The native Waitress hosting route is experimental, not an upstream-certified deployment method.** Current SearXNG documentation describes Granian as officially supported only for its installation container. The traditional native deployment guide is written around Linux package managers, uWSGI and system-level setup; the documented installation container uses Docker or Podman.

This application intentionally avoids Docker as an end-user requirement and does not silently substitute a hosted service. It therefore uses Waitress as an experimental no-admin native route and must not claim official SearXNG cross-platform support from this code alone.

Verified in this development session:

- existing local SearXNG source + venv + Waitress on macOS
- manager launch of the existing source/venv on loopback
- SearXNG homepage returns HTTP 200
- the local research client queries JSON search and maps three results successfully
- manager stops the exact app-owned process and confirms the port is closed
- mocked installer tests cover pinned archive intake, source extraction, venv staging, dependency command, import check and generated settings

Not yet verified:

- actual installer downloading/installing a fresh SearXNG component into the app data folder (the installer itself is tested with a fake archive; the live run reused the prior prototype)
- physical Windows or Linux startup, pip installation, search, shutdown, and upgrade/recovery
- Python and dependency wheel availability on all target architectures, particularly Windows ARM64 and Linux ARM64
- whether Waitress is appropriate for a public release on every target OS

These are release-gating tests. A successful macOS prototype does not establish Windows/Linux compatibility or upstream support.

### Secure download certificates

The installer keeps HTTPS certificate verification enabled. It uses an explicitly configured `SSL_CERT_FILE`/`PIP_CERT` bundle when supplied, otherwise the maintained `certifi` CA bundle packaged with the backend. The same bundle is passed to pip and the local SearXNG child process; the installer never disables TLS verification or changes system-wide certificate settings.
