#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
if ! command -v python3.13 >/dev/null 2>&1; then
  echo "Python 3.13 is required. Install Python 3.13, then run this script again." >&2
  exit 1
fi
PYTHON_VERSION="$(python3.13 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
if [[ "$PYTHON_VERSION" != "3.13" ]]; then
  echo "Python 3.13 is required; found $PYTHON_VERSION." >&2
  exit 1
fi
if [[ ! -x ".venv/bin/python" ]]; then python3.13 -m venv .venv; fi
.venv/bin/python -m pip install --require-hashes -r requirements-dev.lock
.venv/bin/python -m pip install --no-deps --no-build-isolation -e .
.venv/bin/python -m pip check
.venv/bin/python -c "import fastapi, pydantic, pypdf, requests, uvicorn; print('Python helper dependencies are ready.')"
echo
echo "Setup complete."
echo "Next: start Ollama and select an installed model in the website Settings."
echo "Then run: .venv/bin/python scripts/start_web_helper.py --origin https://YOUR-WEBSITE-ORIGIN"
echo "SearXNG can be installed from Settings after you review and approve the installation."
