import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";
import { prebuiltAppConfig } from "@mlc-ai/web-llm";

const web = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const html = readFileSync(join(web, "public/app.html"), "utf8");
const app = readFileSync(join(web, "src/browser-app.js"), "utf8");
const core = readFileSync(join(web, "src/research-core.mjs"), "utf8");
const ids = new Set([...html.matchAll(/id=(["'])([^"']+)\1/g)].map((match) => match[2]));
const references = [...new Set([...app.matchAll(/\$\("([^"]+)"\)/g)].map((match) => match[1]))];

test("all DOM references in the browser application resolve to real HTML elements", () => {
  assert.deepEqual(references.filter((id) => !ids.has(id)), []);
});

test("all visible buttons have an event handler or a delegated navigation action", () => {
  const buttons = [...html.matchAll(/<button\b([^>]*)>/gi)].map((match) => match[1]);
  for (const attributes of buttons) {
    const id = attributes.match(/\bid=(["'])([^"']+)\1/)?.[2];
    const nav = /\bdata-page-link=/.test(attributes);
    const delegated = /\bdata-(?:doc-action|history-action|saved-open|saved-delete)=/.test(attributes);
    if (!id && !nav && !delegated) assert.fail("Button has no stable ID or delegated action: " + attributes);
    if (id) {
      const directHandler = app.includes('$("' + id + '").addEventListener');
      const passwordCancel = id === "pdfPasswordCancelBtn" && app.includes('cancelButton.addEventListener("click", onCancel');
      const passwordSubmit = id === "pdfPasswordSubmitBtn" && app.includes('form.addEventListener("submit", onSubmit');
      assert.ok(directHandler || passwordCancel || passwordSubmit, "Button #" + id + " has no registered event handler.");
    }
  }
});

test("all visible input, select and textarea controls have live event handlers", () => {
  const controls = [...html.matchAll(/<(?:input|select|textarea)\b([^>]*)>/gi)].map((match) => match[1]);
  for (const attributes of controls) {
    const id = attributes.match(/\bid=(["'])([^"']+)\1/)?.[2];
    if (id) {
      const hasHandler = app.includes('$("' + id + '").addEventListener');
      const isConsumed = app.includes('$("' + id + '").value') || app.includes('$("' + id + '").checked');
      const isPasswordFormControl = id === "pdfPasswordInput" && app.includes('form.addEventListener("submit", onSubmit');
      assert.ok(hasHandler || isConsumed || isPasswordFormControl, "Control #" + id + " has no handler or action that consumes its value.");
    }
  }
});

test("unsupported WebGPU devices disable model-loading controls but retain non-AI tools", () => {
  assert.match(app, /function setAiControlsEnabled\(enabled\)/);
  assert.match(app, /if \(!navigator\.gpu\) \{\s*setAiControlsEnabled\(false\)/);
  assert.match(app, /setText\("browserAiText", "This browser does not expose WebGPU\. PDF retrieval and academic metadata search remain available without AI\."\)/);
  assert.match(app, /loadModelFromResearchBtn/);
});

test("model interruption handles WebLLM's synchronous interruptGenerate method safely", () => {
  assert.match(app, /function interruptLocalGeneration\(\)/);
  assert.match(app, /state\.engine\?\.interruptGenerate\?\.\(\)/);
  assert.doesNotMatch(app, /interruptGenerate\(\)\.catch/);
});

test("weak combined synthesis falls back to source-specific paraphrases with copy checks", () => {
  assert.match(app, /Generating a source-specific paraphrase and checking it against/);
  assert.match(app, /claimWords\.slice\(index, index \+ 7\)/);
  assert.match(app, /copy seven consecutive words/);
});

test("local AI evidence selection validates returned IDs and preserves deterministic fallback", () => {
  assert.match(app, /async function selectEvidenceWithLocalAI/);
  assert.match(app, /filter\(id => candidateMap\.has\(id\)\)/);
  assert.match(app, /deterministic relevance ranking/);
  assert.match(app, /on-device AI-assisted selection/);
});

test("AI synthesis rejects empty citations and fills missing claims only from distinct evidence", () => {
  assert.match(app, /meaningfulWords\.length < 5/);
  assert.match(app, /assessment\.status === "One textual match"/);
  assert.match(app, /assessment\.status === "Multiple textual matches"/);
  assert.match(app, /validClaims\.length < 2/);
  assert.match(app, /claimedEvidenceIds\.has\(item\.id\)/);
  assert.match(app, /No AI-generated claims passed the exact-excerpt support check/);
});

test("AI claims require a second local exact-excerpt support check", () => {
  assert.match(app, /You are a strict evidence verifier/);
  assert.doesNotMatch(app, /limitations: \{ type: "array"/);
  assert.match(app, /validateSupportExcerpt\(/);
  assert.match(app, /supported_paraphrase/);
  assert.match(app, /support\.corrected = corrected/);
  assert.match(app, /supportChecks: synthesis\.supportChecks/);
  assert.match(app, /Checking AI claims against exact cited source excerpts on-device/);
  assert.match(core, /normalizedSource\.includes\(normalizedQuote\)/);
  assert.match(core, /wordCount < 8 \|\| wordCount > 25/);
  assert.match(core, /SUPPORT_NEGATION_GROUP/);
  assert.match(html, /exact excerpt from its cited source and a local AI support assessment/);
  assert.match(app, /AI support check passed \(heuristic\)/);
  assert.match(app, /support-excerpt/);
  assert.match(html, /id="reportLimitationsList"/);
  assert.match(app, /setHtml\("reportLimitationsList"/);
});

test("password-protected PDFs are unlocked in the current tab without persistence", () => {
  assert.match(app, /task\.onPassword =/);
  assert.match(app, /pdfjsLib\.PasswordResponses\.INCORRECT_PASSWORD/);
  assert.match(app, /askForPdfPassword\(file\.name, reason\)/);
  assert.match(app, /passwordCancelled/);
  assert.match(html, /id="pdfPasswordDialog"/);
  assert.match(html, /id="pdfPasswordInput"/);
  assert.match(html, /type="password"/);
  assert.match(html, /not stored or transmitted/);
});

test("academic provider settings restore their browser-local preferences", () => {
  assert.match(app, /JSON\.parse\(storageGet\("ara-sources", "\{\}"\)\)/);
  assert.match(app, /crossref: saved\.crossref !== false/);
  assert.match(app, /openAlex: saved\.openAlex !== false/);
});

test("AI summary is assembled only from claims that pass exact source-excerpt checks", () => {
  assert.match(app, /const supportedClaims = \[\]/);
  assert.match(app, /validateSupportExcerpt\(/);
  assert.match(app, /supportChecks\.push\(support\)/);
  assert.match(app, /summary = validClaims\.slice\(0, 2\)\.join/);
  assert.match(app, /one finding that passed the local AI support check/);
  assert.match(app, /No AI-generated claims passed the exact-excerpt support check/);
  assert.match(core, /normalizedSource\.includes\(normalizedQuote\)/);
  assert.match(core, /SUPPORT_NEGATION_GROUP/);
  assert.ok(app.includes("Qwen2.5-3B-Instruct-q4f16_1-MLC"));
});

test("configured browser AI models exist in the pinned WebLLM model registry", () => {
  const ids = [...app.matchAll(/"[^"]+":\s*"([^"]+MLC)"/g)].map((match) => match[1]);
  const available = new Set(prebuiltAppConfig.model_list.map((model) => model.model_id));
  assert.ok(ids.length >= 2);
  for (const id of ids) assert.ok(available.has(id), "Unknown WebLLM model ID: " + id);
});

test("PDF.js worker and license are generated from the pinned package", () => {
  const packageJson = JSON.parse(readFileSync(join(web, "package.json"), "utf8"));
  assert.ok(packageJson.dependencies["pdfjs-dist"]);
  assert.ok(existsSync(join(web, "node_modules/pdfjs-dist/build/pdf.worker.min.mjs")));
  assert.ok(existsSync(join(web, "scripts/build-browser.mjs")));
});

test("browser module bundle and WebLLM worker are build prerequisites", () => {
  const packageJson = JSON.parse(readFileSync(join(web, "package.json"), "utf8"));
  assert.match(packageJson.scripts.build, /build-browser\.mjs && next build/);
  const buildScript = readFileSync(join(web, "scripts/build-browser.mjs"), "utf8");
  assert.match(buildScript, /browser-app\.js/);
  assert.match(buildScript, /webllm-worker\.js/);
  assert.match(buildScript, /pdf\.worker\.min\.mjs/);
});
