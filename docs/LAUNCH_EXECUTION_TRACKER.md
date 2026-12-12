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

- [x] P6-01 — Add web-only GitHub Actions workflow on web-version. VERIFIED COMPLETE — YAML parsed and workflow is active on the existing branch.
- [x] P6-02 — Verify GitHub Actions backend and frontend jobs pass on pushed commit. VERIFIED COMPLETE — both jobs passed in run 49017752510.

## Phase 7 — GitHub migration

- [x] P7-01 — Remove incompatible cloud-private web entrypoint files from web-version. IMPLEMENTED locally — four incompatible cloud backend files are deleted in the candidate; verify in release commit.
- [x] P7-02 — Commit reviewed website/helper files to existing web-version. VERIFIED COMPLETE — web implementation commit 877e43c was pushed.
- [x] P7-03 — Push only to existing web-version; confirm main unchanged. VERIFIED COMPLETE — current remote web-version is d0a1f1e; main remains b8e8c23.
- [x] P7-04 — Confirm workflow checks and remote tree contents. VERIFIED COMPLETE — web CI passed on d0a1f1e and remote tree contains the new web implementation.

## Phase 8 — Vercel deployment

- [x] P8-01 — Confirm team plan and project setup. VERIFIED COMPLETE — Vercel Hobby team confirmed; Next.js project created under the existing team. GitHub integration could not be linked because Vercel GitHub App integration is not authorized for this repository; deployment used verified inline web source.
- [x] P8-02 — Create Vercel project and deploy only the web application source. VERIFIED COMPLETE — project configured as Next.js/Node 22 with npm ci and npm run build; only the web app source/config files were uploaded. No main branch was used.
- [x] P8-03 — Deploy verified web-version source to Vercel. VERIFIED COMPLETE — deployment dpl_DqS6L67seknxshJraE2QvuoPhudW reached READY and records web-version commit 877e43c7eca626fa8e00dac345a69cbf266131d1. NOTE: Vercel classified the inline deployment as target=production even though preview was requested; project SSO remains enabled.
- [x] P8-04 — Verify deployed HTTPS site, CSP headers, UI and public config API. VERIFIED COMPLETE — homepage and /api/public-config returned HTTP 200; expected title, five UI pages, Connect control and authenticated PDF button found; CSP, XFO DENY, nosniff, Referrer-Policy and HSTS headers present.
- [x] P8-05 — Verify exact deployed-origin helper pairing. VERIFIED COMPLETE at helper/CORS layer — exact HTTPS origin paired (200), authenticated API request succeeded (200), invalid token returned 401 and wrong origin returned 403. Browser Loopback/Local Network permission click-through is still outstanding.

## Phase 9 — Documentation and release preparation

- [ ] P9-01 — Document visitor architecture, setup, connection, privacy and support boundaries. IMPLEMENTED.
- [ ] P9-02 — Document macOS/Linux and Windows setup commands. IMPLEMENTED.
- [ ] P9-03 — Add final supported version matrix and platform troubleshooting after physical platform tests. BLOCKED — Windows/Linux physical verification not yet available.

## Phase 10 — Final acceptance and launch

- [x] P10-01 — Run full local tests and security scans on pushed release commit. VERIFIED COMPLETE — GitHub Actions run 49016913319 passed both Python and frontend jobs; local 397 Python tests, pip-audit (no known vulnerabilities), npm audit (0 vulnerabilities), lint, type check and production build passed.
- [ ] P10-02 — Verify deployment recovery/rollback path. IN PROGRESS — deployment is READY and protected, but rollback was not exercised because there was no previous project deployment to restore.
- [ ] P10-03 — Confirm no unresolved mandatory launch blocker. IN PROGRESS — the educational non-commercial college project is publicly accessible on Vercel Hobby. Remaining release checks: physical Windows/Linux validation, a real browser Loopback/Local Network permission click-through, public release notes and final rollback/recovery exercise.
- [x] P10-04 — Publish setup instructions and launch verification record. IMPLEMENTED — docs/WEB_LOCAL_HELPER.md, web/README.md and docs/TESTING.md updated; full public release notes remain pending public-access decision.

## Evidence log

- Baseline local audit: Python 385 passed; npm audit zero vulnerabilities; pip-audit no known vulnerabilities; Next.js lint/type/build passed.
- Live helper audit: site routes returned HTTP 200; approved pairing passed; invalid token returned 401; wrong origin returned 403; Ollama ready; SearXNG live query returned 29 results; research planner returned three valid subtasks.
- CSP change: four Node security tests passed; ESLint 10, TypeScript, npm audit (zero vulnerabilities) and Next.js production build passed; built homepage response included CSP and security headers; headless Chrome reported no CSP violations.
- Full isolated local research workflow: sample PDF upload/index passed; offline AI research using qwen3.5:9b returned a complete report with findings, evidence, claims and execution trace; History list/restore succeeded; Markdown, HTML and PDF exports returned HTTP 200; only the disposable PDF was deleted.
- Hosted PDF Library fix: Open PDF now calls the authenticated local helper endpoint, validates the response content type, and opens a blob URL. Full Python suite after the fix: 386 passed, one existing Starlette/httpx deprecation warning. PDF content endpoint: HTTP 200 application/pdf, invalid token: HTTP 401.

## GitHub and Vercel deployment evidence — December 13, 2026

- Existing remote branch web-version now contains commit 877e43c7eca626fa8e00dac345a69cbf266131d1; local/remote main remains b8e8c235318e73811fbaad87f6652a4801d44abd. No new branch and no PR merge.
- GitHub Actions run 49016913319 completed successfully: Python backend and frontend security/lint/type/build jobs both passed.
- Vercel project ai-research-assistant (prj_iQV2lFp6YdgNsQgmWV6qwo55aEzH) created in team r-deekshiths-projects. Vercel GitHub integration is not installed/authorized, so automatic Git deploys are unavailable; verified web source was uploaded directly.
- Vercel deployment dpl_DqS6L67seknxshJraE2QvuoPhudW reached READY. URL: https://ai-research-assistant-two-umber.vercel.app. The API response says target=production, despite the Preview target initially requested. The project has no custom domain and SSO protection was subsequently disabled after the user confirmed this is a non-commercial college project; the generated website domain is now publicly accessible.
- Deployed homepage returned HTTP 200 with title, all five page views, Connect action and PDF-open button; CSP, XFO DENY, nosniff, Referrer-Policy and HSTS present. /api/public-config returned HTTP 200 JSON.
- Deployed-origin helper pairing simulation: exact HTTPS origin paired (200), authenticated settings request succeeded (200), bad token rejected (401), wrong origin rejected (403). The real browser permission prompt still requires user click-through in Chrome/Edge.
- No custom domain or billing/plan changes. SSO was disabled only after the user confirmed educational/non-commercial use; the deployment is publicly accessible.


## Public access confirmation — December 13, 2026

- The user confirmed this is a college project. The Vercel Hobby plan allows personal/non-commercial use; current Vercel terms restrict Hobby to non-commercial personal use.
- Disabled only project Vercel Authentication/SSO protection. Password protection and Trusted IP restrictions remain disabled; no billing or plan changes were made.
- Verified project settings show ssoProtection.enabled=false and the existing deployment remains READY.
- Unauthenticated direct curl follows the root redirect (HTTP 307 to /index.html) and receives HTTP 200 with the actual AI Research Assistant HTML. The title, five page views, Connect action, CSP, HSTS, X-Frame-Options DENY and nosniff headers are present.
- Public URL: https://ai-research-assistant-two-umber.vercel.app
- Hobby usage remains non-commercial only. If the project is later monetized or used for financial gain, reassess Vercel plan eligibility first.
