import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";
import { buildContentSecurityPolicy } from "../security-policy.mjs";

const web = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const html = readFileSync(join(web, "public/app.html"), "utf8");
const config = JSON.parse(readFileSync(join(web, "vercel.json"), "utf8"));
const headerConfig = config.headers.find((entry) => entry.source === "/(.*)");
const headers = headerConfig?.headers || [];
const policy = headers.find((entry) => entry.key === "Content-Security-Policy")?.value || "";
const directives = Object.fromEntries(policy.split(";").map((part) => {
  const [name, ...values] = part.trim().split(/\s+/);
  return [name, values.join(" ")];
}));

test("Vercel static hosting applies the strict browser-engine CSP and security headers", () => {
  assert.equal(policy, buildContentSecurityPolicy());
  assert.equal(directives["default-src"], "'self'");
  assert.equal(directives["script-src-attr"], "'none'");
  assert.ok(directives["script-src"].includes("'wasm-unsafe-eval'"));
  assert.ok(!directives["script-src"].includes("'unsafe-inline'"));
  assert.ok(!directives["script-src"].includes("'unsafe-eval'"));
  assert.equal(directives["script-src-elem"], "'self'");
  assert.equal(directives["style-src"], "'self'");
  assert.equal(directives["style-src-elem"], "'self'");
  assert.equal(directives["style-src-attr"], "'unsafe-inline'");
  assert.ok(directives["connect-src"].includes("https://api.crossref.org"));
  assert.ok(directives["connect-src"].includes("https://api.openalex.org"));
  assert.ok(directives["connect-src"].includes("https://huggingface.co"));
  assert.ok(directives["connect-src"].includes("https://raw.githubusercontent.com"));
  assert.ok(!directives["connect-src"].includes("127.0.0.1"));
  assert.ok(!directives["connect-src"].includes("localhost"));
  assert.ok(!directives["connect-src"].includes("esm.run"));
  assert.equal(directives["worker-src"], "'self' blob:");
  assert.equal(directives["object-src"], "'none'");
  assert.equal(directives["frame-ancestors"], "'none'");
  assert.equal(headers.find((item) => item.key === "X-Content-Type-Options")?.value, "nosniff");
  assert.equal(headers.find((item) => item.key === "X-Frame-Options")?.value, "DENY");
  assert.equal(headers.find((item) => item.key === "Referrer-Policy")?.value, "no-referrer");
  assert.ok(headers.some((item) => item.key === "Permissions-Policy"));
  assert.ok(headers.some((item) => item.key === "Strict-Transport-Security"));
});

test("the static app loads one same-origin browser bundle and has no inline scripts or handlers", () => {
  const scripts = [...html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/gi)];
  assert.equal(scripts.length, 1);
  assert.match(scripts[0][1], /type="module"/);
  assert.match(scripts[0][1], /src="\/assets\/browser-app\.js"/);
  assert.equal(scripts[0][2].trim(), "");
  assert.equal([...html.matchAll(/\son[a-z][a-z0-9:_-]*\s*=/gi)].length, 0);
  assert.equal([...html.matchAll(/<style\b/gi)].length, 0);
  assert.match(html, /rel="stylesheet" href="\/assets\/app\.css"/);
});

test("deployed browser modules contain no local-helper, upload, analytics or backend dependency", () => {
  const paths = [
    "public/app.html", "src/browser-app.js", "src/research-core.mjs", "src/webllm-worker.js",
  ];
  const source = paths.map((path) => readFileSync(join(web, path), "utf8")).join("\n");
  assert.doesNotMatch(source, /127\.0\.0\.1|localhost|LOCAL_API_BASE|X-Local-Auth|start_web_helper/i);
  assert.doesNotMatch(source, /sendBeacon|google-analytics|segment\.io|mixpanel|hotjar/i);
  assert.doesNotMatch(source, /FormData|\/api\/research\/upload-pdf|\/api\/library\//);
  assert.doesNotMatch(source, /https?:\/\/(?:api\.openai\.com|api\.anthropic\.com|generativelanguage\.googleapis\.com)/i);
});

test("the static application has no server API route and Next.js is configured for export", () => {
  assert.equal(existsSync(join(web, "src/app/api")), false);
  assert.match(readFileSync(join(web, "next.config.ts"), "utf8"), /output:\s*"export"/);
});
