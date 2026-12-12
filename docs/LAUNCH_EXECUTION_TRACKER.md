# Master Launch Execution Tracker

Project: AI Research Assistant — existing local web version
GitHub target: krish29-RJ/AI-Research-Assistant, existing web-version branch only
Vercel team: r-deekshiths-projects (free-plan restrictions apply)

## Status definitions

- NOT STARTED — no implementation work yet.
- IN PROGRESS — work is actively being implemented.
- BLOCKED — a required external dependency or access constraint prevents completion.
- IMPLEMENTED — code or configuration is in place but not yet fully verified.
- TESTING — verification is running or evidence is being collected.
- VERIFIED COMPLETE — required implementation and its acceptance checks passed.

## Scope controls

- Keep the existing Next.js + local Python/FastAPI helper architecture.
- Preserve the original research UI and workflows.
- Keep the desktop application and committed desktop files untouched.
- Update only the existing remote web-version branch; never push to main.
- Do not create branches, merge PR #1, buy services or upgrade hosting plans.
- Never include .env files, signing keys, local data, .venv, node_modules or build output in Git.
- Use Vercel Hobby only for personal/non-commercial use. Commercial use requires a plan whose terms permit it; no paid upgrade is authorized.

## Phase 0 — Scope and hosting eligibility

- [x] P0-01 — Fix the website architecture as hosted Next.js + visitor-owned Python helper. VERIFIED COMPLETE.
- [x] P0-02 — Retain local Ollama, SearXNG, academic search, local PDFs, history and exports. VERIFIED COMPLETE.
- [ ] P0-03 — Confirm use is personal/non-commercial before Vercel Hobby production use. BLOCKED if commercial use is intended.

## Phase 1 — Source preservation and migration

- [x] P1-01 — Inspect local source branch and existing modifications. VERIFIED COMPLETE.
- [x] P1-02 — Fetch and inspect the existing remote web-version branch without changing main. VERIFIED COMPLETE.
- [ ] P1-03 — Reconcile the verified local web implementation on top of the existing remote web-version branch. IN PROGRESS — the local branch is fast-forwarded to eb8ece2; the reviewed file set is being prepared.
- [x] P1-04 — Preserve desktop files and exclude private/local data from the commit. VERIFIED COMPLETE — shared desktop runtime/process/data-path support was restored; only an explicit web-related file list will be staged; local stash snapshot retained.
- [ ] P1-05 — Review final Git diff and secret scan. IN PROGRESS — high-risk credential pattern scan of candidate source passed; final staged-only audit remains.

## Phase 2 — Security hardening

- [x] P2-01 — Add strict script CSP using hashes for the existing UI script and inline handlers. VERIFIED COMPLETE — four Node tests, production build and headless Chrome response check passed.
- [x] P2-02 — Verify loopback-only helper binding, exact Origin/Host validation, direct pairing, token authentication and CORS. VERIFIED COMPLETE — live pairing succeeded, invalid token returned 401, wrong origin/host returned 403, valid API requests succeeded.
- [x] P2-03 — Review every dynamic innerHTML sink; API-sourced text is escaped, URL schemes are allow-listed, numeric values are validated, and no eval/new Function/document.write is used. VERIFIED COMPLETE by source review and Python UI regression suite.
- [x] P2-04 — Verify upload limits, PDF type checks, managed upload paths, failure cleanup and content access. VERIFIED COMPLETE — existing regression suite passed; a disposable PDF uploaded/indexed, authenticated content retrieval returned application/pdf, and the test PDF was deleted.
- [x] P2-05 — Re-run dependency vulnerability scans on the local release candidate. VERIFIED COMPLETE — npm audit found zero vulnerabilities; pip-audit found no known vulnerabilities. Repeat on the final remote commit.

## Phase 3 — Visitor helper installation and onboarding

- [x] P3-01 — Add repeatable macOS/Linux Python setup script. VERIFIED COMPLETE — clean Python 3.13 temporary environment installed hash-locked dependencies and the project, passed pip check and imported the backend.
- [x] P3-02 — Add repeatable Windows PowerShell Python setup script. IMPLEMENTED; PowerShell runtime/physical Windows validation pending.
- [x] P3-03 — Correct visitor instructions to describe direct pairing without an extension. VERIFIED COMPLETE by documentation review.
- [x] P3-04 — Verify setup script on a clean macOS environment. VERIFIED COMPLETE — the same Python 3.13 venv, hash-locked install, editable project install, pip check and runtime import steps passed in a disposable temporary environment.
- [ ] P3-05 — Verify setup script on Windows and Linux. BLOCKED — physical machines/runners pending.
- [ ] P3-06 — Signed standalone installer/background service. NOT STARTED — not required for initial manually installed beta, but needed before a frictionless consumer release.

## Phase 4 — Application functionality

- [x] P4-01 — Full local Python regression suite baseline. VERIFIED COMPLETE — 385 passed in local audit.
- [x] P4-02 — Next.js lint, TypeScript and production build baseline. VERIFIED COMPLETE — repeated after CSP change.
- [x] P4-03 — Live website-to-helper pairing and authentication. VERIFIED COMPLETE — previous live pairing tests.
- [x] P4-04 — Local Ollama model and SearXNG live search. VERIFIED COMPLETE — previous live service test.
- [x] P4-05 — Authenticated research plan API. VERIFIED COMPLETE — previous live test returned three valid subtasks.
- [x] P4-06 — Complete end-to-end offline research, history and export workflow on the current local candidate. VERIFIED COMPLETE — isolated PDF upload/index, qwen3.5:9b research, report generation, History list/restore, Markdown/HTML/PDF exports all passed; the disposable PDF and test data were removed.
- [x] P4-07 — Fix hosted PDF Library Open PDF action so it fetches through the authenticated loopback helper, validates application/pdf and opens a blob URL. VERIFIED COMPLETE — new regression test passed; authenticated local content endpoint returned a valid PDF and rejected an invalid token (401).

## Phase 5 — Browser and platform verification

- [x] P5-01 — Local Chromium production homepage/CSP render check. VERIFIED COMPLETE — HTTP 200; five page views and Connect action rendered; CSP/security headers present; zero CSP violations or JavaScript error lines. The PDF action has regression/API coverage; CDP click-through was not completed.
- [ ] P5-02 — Test deployed HTTPS loopback permission and connection. NOT STARTED.
- [ ] P5-03 — Physical Windows/Chrome and Edge validation. BLOCKED — Windows device needed.
- [ ] P5-04 — Physical Linux/Chrome and Edge validation. BLOCKED — Linux device needed.
- [ ] P5-05 — Clearly document unsupported browsers and platform requirements. IMPLEMENTED.

## Phase 6 — Continuous integration

- [x] P6-01 — Add web-only GitHub Actions workflow on web-version. IMPLEMENTED and YAML-parsed locally; workflow includes Python pip-audit and npm audit. Remote job results remain pending after push.
- [ ] P6-02 — Verify GitHub Actions backend and frontend jobs pass on pushed commit. NOT STARTED.

## Phase 7 — GitHub migration

- [x] P7-01 — Remove incompatible cloud-private web entrypoint files from web-version. IMPLEMENTED locally — four incompatible cloud backend files are deleted in the candidate; verify in release commit.
- [ ] P7-02 — Commit reviewed website/helper files to existing web-version. IN PROGRESS — staged candidate contains the explicit 41-file web-only set.
- [ ] P7-03 — Push only to existing web-version; confirm main unchanged. NOT STARTED.
- [ ] P7-04 — Confirm workflow checks and remote tree contents. NOT STARTED.

## Phase 8 — Vercel deployment

- [ ] P8-01 — Confirm team plan and Git-connected project setup. NOT STARTED.
- [ ] P8-02 — Create/link project with Root Directory web without deploying main. NOT STARTED.
- [ ] P8-03 — Deploy the verified web-version commit. NOT STARTED.
- [ ] P8-04 — Verify deployed HTTPS site, CSP headers, UI and public config API. NOT STARTED.
- [ ] P8-05 — Verify deployed-origin helper pairing. NOT STARTED.

## Phase 9 — Documentation and release preparation

- [ ] P9-01 — Document visitor architecture, setup, connection, privacy and support boundaries. IMPLEMENTED.
- [ ] P9-02 — Document macOS/Linux and Windows setup commands. IMPLEMENTED.
- [ ] P9-03 — Add exact supported version requirements and troubleshooting after platform tests. NOT STARTED.

## Phase 10 — Final acceptance and launch

- [ ] P10-01 — Run final full test suite and security scans on release commit. NOT STARTED.
- [ ] P10-02 — Verify clean deployment and rollback path. NOT STARTED.
- [ ] P10-03 — Confirm no unresolved mandatory launch blocker. NOT STARTED.
- [ ] P10-04 — Publish release notes and final run instructions. NOT STARTED.

## Evidence log

- Baseline local audit: Python 385 passed; npm audit zero vulnerabilities; pip-audit no known vulnerabilities; Next.js lint/type/build passed.
- Live helper audit: site routes returned HTTP 200; approved pairing passed; invalid token returned 401; wrong origin returned 403; Ollama ready; SearXNG live query returned 29 results; research planner returned three valid subtasks.
- CSP change: four Node security tests passed; ESLint 10, TypeScript, npm audit (zero vulnerabilities) and Next.js production build passed; built homepage response included CSP and security headers; headless Chrome reported no CSP violations.
- Full isolated local research workflow: sample PDF upload/index passed; offline AI research using qwen3.5:9b returned a complete report with findings, evidence, claims and execution trace; History list/restore succeeded; Markdown, HTML and PDF exports returned HTTP 200; only the disposable PDF was deleted.
- Hosted PDF Library fix: Open PDF now calls the authenticated local helper endpoint, validates the response content type, and opens a blob URL. Full Python suite after the fix: 386 passed, one existing Starlette/httpx deprecation warning. PDF content endpoint: HTTP 200 application/pdf, invalid token: HTTP 401.
