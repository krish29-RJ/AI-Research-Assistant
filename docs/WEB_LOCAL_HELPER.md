# Public Web App and Local Helper

## Architecture

- The Next.js application is the public website and is hosted on Vercel.
- The original browser interface is served from web/public/index.html; its source of truth is ui/index.html.
- Each visitor runs the Python FastAPI research engine on their own computer at 127.0.0.1:8000.
- The website pairs with the local helper after the visitor selects Connect to this computer.
- Vercel hosts only the frontend. It does not run Ollama, SearXNG, research jobs, PDF indexing or the visitor's research history.

A browser cannot silently install software or start local programs. Visitors install Python dependencies and start the local helper themselves. The helper must remain running while the website is in use.

## Visitor setup

### 1. Install Python dependencies

Install Python 3.13, download or clone this repository at the same release as the website, and run the included setup script.

macOS / Linux:
~~~bash
bash scripts/install_web_helper.sh
~~~

Windows PowerShell:
~~~powershell
.\scripts\install_web_helper.ps1
~~~

The scripts create an isolated .venv, install the hash-locked Python dependencies, install the local project package, and check dependency consistency. They do not install Ollama, download AI models, install SearXNG, or change system-wide Python packages.

### 2. Start the local helper

Use the exact origin of the website:
~~~bash
# macOS / Linux
.venv/bin/python scripts/start_web_helper.py --origin https://YOUR-WEBSITE-ORIGIN
# Windows PowerShell
.venv\Scripts\python.exe scripts\start_web_helper.py --origin https://YOUR-WEBSITE-ORIGIN
~~~

For local development, use http://localhost:3000.

The helper binds only to 127.0.0.1:8000, generates a fresh random token per process, and does not print the token. It accepts direct pairing only from the exact website origin. Closing the helper invalidates the token.

### 3. Connect and configure AI/search

Open the website and select Connect to this computer. If Chromium asks for Loopback / Local Network permission, approve it for the website. The website requests a session token directly from the helper and verifies the authenticated API connection. The current flow does not require a browser extension or manual token copying.

Install Ollama separately using its official installer, then select an installed model in Settings. SearXNG can be installed from Settings after the user reviews and approves the installation.

## Local web development

Terminal 1 — local helper:
~~~bash
.venv/bin/python scripts/start_web_helper.py --origin http://localhost:3000
~~~

Terminal 2 — Next.js:
~~~bash
cd web
npm ci
npm run dev
~~~

Open http://localhost:3000 and select Connect.

## Vercel deployment

Configure the Vercel project root directory as web. The web folder contains its own Next.js package manifest and the self-contained interface in public/index.html.

After deployment, visitors must start their local helper with the exact production or preview HTTPS origin. The local helper must never be exposed on a public or LAN interface. Custom domains are supported when their exact HTTPS origin is supplied to the helper.

## Connection and privacy notes

- The helper binds to loopback and rejects non-loopback Host headers.
- Pairing is accepted only from the exact website origin supplied to the helper at startup.
- The helper token is generated per process. The website stores it in the current tab's session storage to authenticate API calls.
- The website enforces a Content Security Policy. The application script and existing inline event handlers are authorized by SHA-256 hashes; arbitrary inline JavaScript and eval are not allowed.
- The CSP permits connections to the exact loopback API endpoint required by the helper.
- Chromium Loopback / Local Network permission and exact CORS origin checks apply.
- The helper must never be exposed on 0.0.0.0, token checks must not be disabled, and wildcard CORS origins must not be configured.
- Offline PDFs, uploaded files, exports and SQLite history are stored by the local backend on the visitor's computer.
- Online research uses the visitor's local SearXNG plus configured academic providers. Online queries require internet access.
- Hybrid mode requires per-run approval before sending search terms to arXiv and Crossref.
- The default architecture does not require paid AI or hosted search APIs, but external service availability and platform usage limits still apply.

Browser compatibility: the loopback permission flow is designed for supported Chromium-based browsers. Firefox and Safari have not been validated for this workflow.

## Validation

From the repository root:
~~~bash
.venv/bin/python -m pytest -q
~~~

From web/:
~~~bash
npm ci
npm run test:security
npm run lint
npx tsc --noEmit
npm run build
~~~

The optional extension/ directory is a legacy connector and is not required by the current direct website-pairing flow.

## Packaging status

A signed standalone installer and background service are not yet provided. Visitors currently run the included setup script once and start the helper manually from a terminal. The current scripts support dependency setup on macOS/Linux and Windows; physical Windows/Linux validation is still required before claiming cross-platform support.
