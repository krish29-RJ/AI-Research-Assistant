# AI Research Assistant Web Version — implementation tracker

**Last updated:** 2026-12-18
**Repository:** `krish29-RJ/AI-Research-Assistant`
**Implementation branch:** `web-version` only
**Starting / current pre-commit head:** `cd54945cf3c218a272bbca8c8d52410afcf7b3d2` (implementation changes are staged/working-tree only; no commit yet)
**Protected `main` at baseline:** `b8e8c235318e73811fbaad87f6652a4801d44abd`
**Production URL:** https://ai-research-assistant-two-umber.vercel.app

This file records evidence, not assumptions. `PASS` means the feature was implemented and verified. `FAIL` means the tested implementation did not meet the acceptance criterion. `BLOCKED` means an external condition or missing verification capability prevents completion. `NOT APPLICABLE` is used only where the agreed scope explicitly permits a documented exclusion.

## Phase 0 — baseline and protection

| Requirement | Status | Files / evidence | Remaining |
|---|---|---|---|
| Confirm actual branch and starting commit | PASS | `git branch --show-current`, `git rev-parse HEAD`; branch `web-version`, head `cd54945…` | None |
| Confirm remote branch and protected `main` baseline | PASS | `origin/web-version` matched starting head; `origin/main` recorded as `b8e8c235…` | Recheck immediately before every commit/push |
| Preserve existing project and Vercel project | PASS | Existing repo/project metadata inspected; no replacement project created | Production deployment verification remains in Phase 9 |
| Avoid desktop changes and unrelated local work | PASS | Pre-existing desktop deletions, handover edits and untracked extension/legacy files remain untouched and unstaged; only web scope is staged | Recheck staged path list before commit |

## Phase 1 — remove local-helper dependency

| Requirement | Status | Files / evidence | Remaining |
|---|---|---|---|
| Static browser app does not require Python/helper/Ollama/SearXNG | PASS | `web/public/app.html`, `web/src/browser-app.js`, `web/src/app/api/` removal, `scripts/privacy.test.mjs` | Production smoke test |
| No loopback/localhost API or pairing token | PASS | Browser code search, privacy tests, browser network capture | Production network capture |
| Visitor setup instructions are installation-free | PASS | `README.md`, `web/README.md`, `docs/WEB_BROWSER_ONLY.md`, retired `docs/WEB_LOCAL_HELPER.md` | None |
| Browser-native diagnostics replace helper connection status | PASS | WebGPU/model/provider/PDF status controls; simulated unsupported-WebGPU test | Production browser verification |

## Phase 2 — browser AI engine

| Requirement | Status | Files / evidence | Remaining |
|---|---|---|---|
| WebGPU detection and unsupported-device handling | PASS | `web/src/browser-app.js`; real M4 adapter and simulated `navigator.gpu` absence; AI controls disabled while PDF research remains available | Production browser check |
| WebLLM 0.5B model load, cache and actual on-device inference | PASS | Chrome 159 on the connected M4 loaded Qwen2.5 0.5B and ran local inference; strict output validation withheld weak claims | Repeat production-domain capability check |
| Local model planning/subquery generation | PASS | `generateResearchPlan`; browser preview generated subqueries; deterministic fallback | Monitor model quality |
| Structured output, evidence-ID and source-copy validation | PASS | `parseSynthesis`, validation in `browser-app.js`; invalid output withheld | None for safety behavior |
| Useful citation-validated AI summary/claims from 0.5B/1.5B models | FAIL | Actual 0.5B and 1.5B inference ran on WebGPU; 1.5B produced uncited or malformed paraphrases that were withheld by strict citation, source-copy and text-overlap checks | Verify 3B model and improve evidence-grounded output; never weaken safeguards |
| 1.5B model full download and inference | PASS | Qwen2.5 1.5B completed its browser download from public model hosting, loaded on the M4 WebGPU adapter and executed real local inference; synthesis quality remains FAIL above | Improve/verify citation-grounded output and repeat on production origin |
| Optional 3B higher-quality model | BLOCKED | Qwen2.5 3B download completed and the browser reports `Browser AI ready`; 1.66 GB of model weights cached and loaded on the M4 WebGPU device | Run evidence-grounded inference and verify citations/claim quality; this is an added optional model, not a cloud fallback |
| Streaming and cancellation | PASS | WebLLM stream; cancellation test stopped synthesis, marked remaining subtasks cancelled and restored controls | Cancellation can take several seconds |
| No hosted AI fallback/API key | PASS | `scripts/privacy.test.mjs`, source/dependency audit; inference remains in browser worker | Production network confirmation |

## Phase 3 — browser-only PDF engine

| Requirement | Status | Files / evidence | Remaining |
|---|---|---|---|
| Multiple PDFs and page-aware PDF.js extraction | PASS | `web/src/browser-app.js`, `web/src/research-core.mjs`; two PDFs loaded in one browser session | None |
| Page-aware chunking, ranking and exact page citations | PASS | `research-core.test.mjs`; real PDF pages cited in browser results | None |
| Per-document identity and removal cleanup | PASS | Stable `documentId`; browser test removed one of two PDFs and confirmed only remaining PDF supplied evidence | None |
| 20 MB file bound, five-PDF session cap and corrupt-file rejection | PASS | Real browser test rejected a 21 MB sparse PDF, accepted five PDFs, refused a sixth, and rejected an invalid/corrupt PDF | None for these cases |
| 250-page and 1,000,000 extracted-character boundaries | PASS | Real browser upload rejected a 251-page PDF and a PDF whose PDF.js extraction exceeded 1,000,000 characters | None |
| Password-protected PDF behavior | PASS | Browser verified the local dialog and cancellation cleanup; PDF.js `onPassword` callback decrypted a public encrypted fixture and extracted its page text. The form passes the transient input to `updatePassword`; no persistence or network path exists. Browser automation did not type the fixture credential into the field | No code task; optional manual UI click-through if desired |
| Scanned-image OCR | NOT APPLICABLE | OCR is explicitly unsupported and disclosed; agreed plan permits documenting this when reliable free browser OCR is unavailable | None unless OCR is added later |
| Original PDF and extracted text never leave browser | PASS | Privacy tests and browser network capture across PDF-only and Hybrid; only approved Hybrid query strings were sent | Production network confirmation |

## Phase 4 — free academic providers

| Requirement | Status | Files / evidence | Remaining |
|---|---|---|---|
| Crossref browser search and metadata validation | PASS | `web/src/research-providers.mjs`, provider tests; live browser requests returned HTTP 200 | Production-domain CORS check |
| OpenAlex browser search and metadata validation | PASS | Provider tests and live browser requests returned HTTP 200 | Quotas remain external and variable |
| arXiv browser API | NOT APPLICABLE | Current public Atom API response does not grant browser CORS; the plan permits a documented fallback when a free provider is not browser-accessible | Recheck if provider CORS policy changes; do not proxy |
| arXiv direct-search fallback | PASS | Online mode exposes a direct arXiv search link instead of pretending an API query succeeded | None unless arXiv enables CORS |
| Request pacing, retry/backoff and quota-safe failure | PASS | Provider tests; sequential subtask rate test enforces per-provider spacing; 429 path stops without paid fallback | Production monitoring |
| Deduplication, relevance ranking, DOI/URL validation | PASS | `research-core.test.mjs`, `research-providers.test.mjs` | None |
| General web search without paid proxy | NOT APPLICABLE | No general web crawler/search API is configured; direct public search links are provided as documented fallback | None within zero-cost browser-only scope |

## Phase 5 — research orchestration

| Requirement | Status | Files / evidence | Remaining |
|---|---|---|---|
| Online mode | PASS | Three subtasks executed sequentially; 6 provider requests returned HTTP 200; 20 deduplicated academic records | Production test |
| PDF-only mode | PASS | Three subtasks executed from local PDF passages; zero academic-provider requests | Production test |
| Hybrid mode and exact outbound-query approval | PASS | Consent displayed all three exact queries; cancel produced zero requests; accept sent only those query strings | Production test |
| Research plan, subqueries and per-subtask progress | PASS | Local model planning with deterministic fallback; task statuses/counts update during actual execution | Continue quality monitoring |
| Evidence organization, citation validation and contradiction flags | PASS | Unit tests and browser workflows; limitations identify text-overlap/contradiction checks as heuristics | Scientific validation remains human-reviewed |
| AI claim generation meeting evidence quality threshold | FAIL | Tested 0.5B output failed title/copy/text-overlap checks and was withheld | Stronger model or improved synthesis quality required |
| Cancellation and partial-result behavior | PASS | Provider abort and WebLLM cancellation tested; cancellation restores UI controls | Production test |

## Phase 6 — history, library and exports

| Requirement | Status | Files / evidence | Remaining |
|---|---|---|---|
| Session-only default history | PASS | Browser reload cleared default history | None |
| Optional browser-local saved reports | PASS | Explicit opt-in/save/open/delete tested; saved reports omit PDF passages and extracted PDF text | Production storage check |
| Temporary PDF library and individual removal | PASS | Multiple-PDF upload, library display, remove and stale-passage test | None |
| Markdown, HTML and PDF downloads | PASS | Markdown/PDF UI downloads tested earlier; latest browser test downloaded formatted HTML with headings, lists, source links and exact PDF page citations; HTML unit tests reject unsafe markup/URLs; PDF parser verifies multipage output | PDF export uses standard fonts; non-Latin glyph coverage is limited |
| Clear research data and model cache separately | PASS | Clearing research data preserved cached model files; actual browser control deleted only the selected 1.5B model cache while the separate 3B download continued | Production-origin smoke test |

## Phase 7 — settings and status management

| Requirement | Status | Files / evidence | Remaining |
|---|---|---|---|
| Remove obsolete Ollama/SearXNG/local-service settings | PASS | Static app/settings audit | None |
| Browser AI/model selection/cache status controls | PASS | UI contract tests; 1.5B loaded and ran inference; 3B option is registered and its download is in progress | Complete 3B runtime verification; synthesis quality remains FAIL for tested 0.5B/1.5B outputs |
| Privacy, source and temporary-data settings | PASS | UI contract tests and browser workflows | Production check |
| Every visible control has a handler or consumes its value | PASS | `scripts/ui-contract.test.mjs` | Manual production click-through |
| Unsupported AI controls disabled while non-AI tools remain | PASS | Simulated unsupported-WebGPU browser test | Production check |

## Phase 8 — privacy, security and zero-cost enforcement

| Requirement | Status | Files / evidence | Remaining |
|---|---|---|---|
| No PDF upload, PDF text transfer or cloud research storage | PASS | `scripts/privacy.test.mjs`; browser network capture | Production network confirmation |
| No analytics/telemetry containing research data | PASS | Static source/dependency/config audit | Production network confirmation |
| No paid AI/search/OCR/proxy/backend fallback | PASS | Dependency/config/source audit; provider quota test; no payment credentials/API keys | External provider policies can change |
| External content treated as untrusted; output sanitized | PASS | HTML escaping, URL validation, report export tests | Production CSP check |
| CSP and security header configuration | PASS | `web/vercel.json`, `security-policy.test.mjs` | Verify actual deployed response headers |
| Free provider quotas described honestly | PASS | `docs/WEB_BROWSER_ONLY.md`, README and provider notices | Recheck provider policy changes periodically |

## Phase 9 — existing Vercel deployment

| Requirement | Status | Files / evidence | Remaining |
|---|---|---|---|
| Existing Vercel project/repository connection | PASS | Vercel project metadata and existing deployment metadata inspected | Recheck before production deployment |
| Static export and `out/` build | PASS | `next.config.ts`, `web/vercel.json`; local production build succeeds | Verify Vercel build output |
| Security headers/CSP in Vercel configuration | PASS | `web/vercel.json` and automated CSP tests | Production response-header verification |
| Push and deploy only existing `web-version` branch | BLOCKED | No implementation commit/push has yet been made | Commit/push exact staged web files, then verify deployment branch/commit |
| Production domain smoke test | BLOCKED | Current production site still points to baseline deployment | Verify root, assets, CSP, workers, provider CORS and real workflows after deployment |

## Phase 10 — final release verification

| Requirement | Status | Files / evidence | Remaining |
|---|---|---|---|
| TypeScript, lint, tests, audit and static build | PASS | Latest complete run: 47 tests passed, lint passed, typecheck passed, npm audit reported 0 vulnerabilities, static production build passed | Rerun after final commit if any code changes |
| Browser integration tests | PASS | Real M4 WebGPU 0.5B and 1.5B inference execution (synthesis quality gate withheld malformed/uncited output); live Online/PDF-only/Hybrid, consent cancel/accept, multi-PDF, page citations, 251-page and >1M-character rejection, encrypted-PDF prompt/cancel plus PDF.js callback decryption, corrupt/oversize, five-file cap, Markdown/PDF downloads, formatted HTML download verified after rebuild, saved history, cancellation, unsupported-device simulation, mobile/tablet overflow tests, encrypted-PDF dialog at 390px with no horizontal overflow | Production-domain repeat; AI synthesis quality remains FAIL |
| Production WebGPU inference | BLOCKED | Local preview origin completed real 0.5B and 1.5B model loading/inference; production site still points to baseline deployment | Deploy the new static app, then verify real production-origin model loading/inference on compatible hardware |
| Production PDF privacy and provider network | BLOCKED | Local browser network capture passed | Verify production origin |
| Production deployment and release sign-off | BLOCKED | Not deployed yet | Complete deployment and production smoke tests; resolve AI synthesis quality failure |

## Current next actions

1. Finish the optional 3B model download and test real inference; improve evidence-grounded synthesis quality without weakening citation/source-copy checks.
2. Recheck branch head and stage only the intended web implementation/docs/workflow files. Do not stage the unrelated pre-existing desktop deletions, extension files, `web/AGENTS.md` or `web/legacy/`.
3. Commit and push only to `web-version`; verify `main` remains unchanged.
4. Verify the Vercel deployment uses the expected commit, root directory `web`, static output and Hobby plan; do not enable billable features.
5. Verify production CSP/security headers, assets/workers, root routing, provider requests, PDF privacy and user workflows.
6. Update this tracker with the final commit SHA, deployment ID and actual production evidence. Do not declare 100% while any `FAIL` or `BLOCKED` item remains.

## Worktree preservation note

At the start of implementation, the local checkout contained unrelated desktop deletions and untracked extension/legacy files. These are not part of this web conversion and must remain unstaged. No `git add -A` or broad staging command is permitted.
