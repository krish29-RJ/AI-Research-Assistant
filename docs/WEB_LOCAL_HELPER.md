# Legacy web local-helper architecture — retired

This document describes the previous website-to-local-Python-helper design. It is retained only as historical documentation.

**It is not the current web architecture and must not be used for new web deployments.** The current web-version branch is an installation-free static application. Visitors do not install or run Python, Ollama, SearXNG, a local helper, browser extension or connector. The website processes PDFs in the browser and optionally runs AI locally through WebLLM/WebGPU.

For current architecture, privacy boundaries, provider limits, development and deployment instructions, see [WEB_BROWSER_ONLY.md](WEB_BROWSER_ONLY.md).

The old helper implementation and its tests remain in the repository for historical/desktop work. They are not part of the static web runtime.
