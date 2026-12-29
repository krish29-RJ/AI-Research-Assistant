import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

const web = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const read = (path) => readFileSync(join(web, path), "utf8");
const app = read("src/browser-app.js");
const core = read("src/research-core.mjs");
const providers = read("src/research-providers.mjs");
const worker = read("src/webllm-worker.js");
const html = read("public/app.html");
const packageJson = JSON.parse(read("package.json"));

test("PDF processing never uploads, posts, or sends file bytes to a remote service", () => {
  assert.match(app, /file\.arrayBuffer\(\)/);
  assert.match(app, /pdfjsLib\.getDocument\(\{\s*data:\s*bytes/);
  assert.doesNotMatch(app, /FormData|XMLHttpRequest|sendBeacon|\/api\//i);
  assert.doesNotMatch(worker, /fetch\s*\(|XMLHttpRequest|sendBeacon|FormData/i);
  assert.doesNotMatch(html, /action\s*=|method\s*=\s*["']post/i);
  assert.doesNotMatch([app, core, providers, worker, html].join("\n"), /127\.0\.0\.1|localhost|LOCAL_API_BASE|X-Local-Auth|start_web_helper/i);
});

test("external research requests are limited to Crossref and keyless OpenAlex metadata", () => {
  assert.match(providers, /https:\/\/api\.crossref\.org\/works/);
  assert.match(providers, /https:\/\/api\.openalex\.org\/works/);
  assert.doesNotMatch(providers, /api_key\s*[:=]|Authorization\s*:/i);
  assert.doesNotMatch([app, core, providers, worker].join("\n"), /https?:\/\/(?:api\.openai\.com|api\.anthropic\.com|generativelanguage\.googleapis\.com)/i);
  assert.doesNotMatch(JSON.stringify(packageJson.dependencies), /openai|anthropic|google-genai|tavily|serpapi|render|supabase|firebase/i);
});

test("PDF-only mode makes no academic provider request and Hybrid requires exact-query approval", () => {
  assert.match(app, /if \(state\.mode !== "pdf"\)\s*\{[\s\S]*?searchAcademic\(task\.query/);
  assert.match(app, /if \(state\.mode === "hybrid" &&/);
  assert.match(app, /const outboundQueries = plan\.map/);
  assert.match(app, /window\.confirm\(consentText\)/);
  assert.match(app, /No PDF file, extracted text, passage, filename or report will be sent/);
  assert.match(html, /Hybrid shares only the exact queries shown for approval/);
});

test("default history is memory-only and optional persistent reports omit extracted PDF passages", () => {
  assert.match(app, /history:\s*\[\]/);
  assert.doesNotMatch(app, /sessionStorage\.setItem|localStorage\.setItem\(["']ara-history/);
  assert.match(app, /if \(!state\.savedReportsEnabled\)/);
  const savedBlock = app.match(/const safeReport = \{([\s\S]*?)\n\s*\};/);
  assert.ok(savedBlock);
  assert.match(savedBlock[1], /findings: state\.report\.findings\.filter/);
  assert.match(savedBlock[1], /!\/\^\\\[P\\d\+\\]\/\.test\(finding\)/);
  assert.match(savedBlock[1], /supportChecks:.*sourceType === "paper"/);
  assert.doesNotMatch(savedBlock[1], /passages:|\.text/);
  const clearBlock = app.match(/function clearResearchData\(\) \{([\s\S]*?)\n\}/);
  assert.ok(clearBlock);
  for (const marker of ["state.documents = []", "state.passages = []", "state.history = []", "state.report = null", '$("pdfFileInput").value = ""']) assert.ok(clearBlock[1].includes(marker), "Missing temporary-data cleanup: " + marker);
  assert.match(app, /state.history = state.history.filter\(report => !usesDocument\(report\)\)/);
  assert.match(app, /splitPageIntoChunks\(text, pageNumber, file.name, 1400, documentId\)/);
  assert.match(app, /state.passages = state.passages.filter\(passage => passage.documentId !== doc.id && passage.document !== doc.name\)/);
});

test("PDF processing is bounded and scanned-image OCR is explicitly unsupported", () => {
  assert.match(app, /PDF_MAX_BYTES = 20 \* 1024 \* 1024/);
  assert.match(app, /PDF_MAX_PAGES = 250/);
  assert.match(app, /PDF_MAX_FILES = 5/);
  assert.match(app, /PDF_MAX_CHARS = 1_000_000/);
  assert.match(app, /OCR is not supported/);
  assert.match(html, /Scanned-image OCR is not provided/i);
});

test("browser model inference is local and no hosted AI fallback exists", () => {
  assert.match(app, /CreateWebWorkerMLCEngine/);
  assert.match(worker, /WebWorkerMLCEngineHandler/);
  assert.match(app, /No cloud AI fallback was used/);
  assert.doesNotMatch(app, /api\.openai\.com|api\.anthropic\.com|generativelanguage\.googleapis\.com/);
});
