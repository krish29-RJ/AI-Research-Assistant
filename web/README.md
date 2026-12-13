# AI Research Assistant — Web App

This folder contains the public Next.js frontend. The original application interface is served from public/index.html; its source of truth remains ui/index.html.

## Local development

From the repository root, install the local Python helper dependencies.

macOS / Linux:
~~~bash
bash scripts/install_web_helper.sh
~~~

Windows PowerShell:
~~~powershell
.\scripts\install_web_helper.ps1
~~~

Start the helper in one terminal, using the exact site origin.
~~~bash
# macOS / Linux
.venv/bin/python scripts/start_web_helper.py --origin http://localhost:3000
# Windows PowerShell
.venv\Scripts\python.exe scripts\start_web_helper.py --origin http://localhost:3000
~~~

Keep the helper terminal open while researching. It binds only to 127.0.0.1:8000, generates a fresh session token per run and never prints the token.

In a second terminal:
~~~bash
cd web
npm ci
npm run dev
~~~

Open http://localhost:3000 and select Connect to this computer. Approve the browser's Loopback / Local Network permission if prompted. The current flow pairs directly; a browser extension and manual token copying are not required.

## Visitor requirements

- Python 3.13 and the repository's locked Python dependencies.
- Ollama installed locally with a compatible model selected in Settings.
- Local SearXNG enabled or installed from Settings after explicit approval.
- A supported Chromium-based browser with Loopback / Local Network permission enabled for the website.
- The local helper running with the exact website origin.

After deployment, start the helper using the exact production HTTPS origin:
~~~bash
.venv/bin/python scripts/start_web_helper.py --origin https://YOUR-WEBSITE-ORIGIN
~~~

Firefox and Safari are not currently validated for the public website-to-loopback workflow.

## Chrome Web Store panel

The website displays a Chrome Web Store panel only when a valid published listing URL is configured. Before publication, visitors see a publishing-pending state rather than a broken or invented link.

After the extension has actually been published, set the Vercel environment variable CHROME_WEB_STORE_URL to the exact public listing URL and redeploy. The direct website-pairing workflow does not require the extension, so this panel is optional.

## Security

- The local helper binds only to loopback and checks the exact approved website origin and session token.
- The website uses a Content Security Policy that hashes the existing inline application script and approved inline event handlers. JavaScript unsafe-inline and unsafe-eval are not enabled.
- The CSP allows only the loopback API endpoint required by the helper.
- Do not expose the helper on 0.0.0.0, use wildcard CORS, disable token checks or bypass browser permission prompts.
- Offline PDFs, uploaded files, exports and SQLite history remain on the visitor's computer.

## Build and validate

~~~bash
npm ci
npm run test:security
npm run lint
npx tsc --noEmit
npm run build
~~~

The Python test suite is run from the repository root with .venv/bin/python -m pytest -q (Windows: .venv\Scripts\python.exe -m pytest -q).

## Deployment

Set the Vercel project root directory to web. Vercel hosts only the frontend; the research engine, Ollama, SearXNG, PDF indexing and research history run on each visitor's computer.

See ../docs/WEB_LOCAL_HELPER.md for architecture, setup, privacy boundaries and troubleshooting.
