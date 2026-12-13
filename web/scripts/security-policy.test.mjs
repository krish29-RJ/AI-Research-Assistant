import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import test from "node:test";
import { buildContentSecurityPolicy, sha256Source } from "../security-policy.mjs";

const __dirname = dirname(fileURLToPath(import.meta.url));
const html = readFileSync(join(__dirname, "../public/index.html"), "utf8");

function directive(policy, name) {
  return policy.split(";").map(value => value.trim()).find(value => value.startsWith(name + " "));
}

test("CSP authorizes the exact inline application script by SHA-256", () => {
  const scripts = Array.from(
    html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi),
    match => match[1],
  ).filter(source => source.trim().length > 0);
  assert.equal(scripts.length, 1);

  const policy = buildContentSecurityPolicy(html);
  const scriptDirective = directive(policy, "script-src-elem");
  assert.ok(scriptDirective);
  assert.ok(scriptDirective.includes(sha256Source(scripts[0])));
  assert.ok(!scriptDirective.includes("'unsafe-inline'"));
});

test("CSP allows only the exact existing inline event handlers", () => {
  const handlers = Array.from(
    html.matchAll(/\son[a-z][a-z0-9:_-]*\s*=\s*(?:"([^"]*)"|'([^']*)')/gi),
    match => match[1] ?? match[2] ?? "",
  );
  const policy = buildContentSecurityPolicy(html);
  const handlerDirective = directive(policy, "script-src-attr");

  assert.equal(handlers.length, 12);
  assert.ok(handlerDirective);
  assert.ok(handlerDirective.includes("'unsafe-hashes'"));
  for (const handler of new Set(handlers)) {
    assert.ok(handlerDirective.includes(sha256Source(handler)), "Missing handler hash: " + handler);
  }
  assert.ok(!handlerDirective.includes("'unsafe-inline'"));
});

test("CSP restricts connections and disables dangerous resource types", () => {
  const policy = buildContentSecurityPolicy(html);
  assert.ok(policy.includes("default-src 'self'"));
  assert.ok(policy.includes("connect-src 'self' http://127.0.0.1:8000"));
  assert.ok(policy.includes("object-src 'none'"));
  assert.ok(policy.includes("frame-ancestors 'none'"));
  assert.ok(policy.includes("base-uri 'self'"));
  assert.ok(policy.includes("form-action 'self'"));
  assert.ok(!policy.includes("'unsafe-eval'"));
});

test("CSP generation fails closed when the UI script is missing", () => {
  assert.throws(
    () => buildContentSecurityPolicy("<html><body>No application script</body></html>"),
    /does not contain an inline application script/,
  );
});
