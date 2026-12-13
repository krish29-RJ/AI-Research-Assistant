import { createHash } from "node:crypto";

export function sha256Source(source) {
  return "'sha256-" + createHash("sha256").update(source, "utf8").digest("base64") + "'";
}

export function buildContentSecurityPolicy(html) {
  if (typeof html !== "string" || !html) {
    throw new TypeError("The public UI HTML is required to build the Content Security Policy.");
  }

  const inlineScripts = Array.from(
    html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi),
    match => match[1],
  ).filter(source => source.trim().length > 0);

  if (inlineScripts.length === 0) {
    throw new Error("The public UI does not contain an inline application script to authorize.");
  }

  const scriptHashes = [...new Set(inlineScripts.map(sha256Source))];
  const handlerValues = Array.from(
    html.matchAll(/\son[a-z][a-z0-9:_-]*\s*=\s*(?:"([^"]*)"|'([^']*)')/gi),
    match => match[1] ?? match[2] ?? "",
  );
  const handlerHashes = [...new Set(handlerValues.map(sha256Source))];

  const directives = [
    "default-src 'self'",
    "base-uri 'self'",
    "object-src 'none'",
    "frame-ancestors 'none'",
    "form-action 'self'",
    "script-src 'self'",
    "script-src-elem 'self' " + scriptHashes.join(" "),
    "script-src-attr 'unsafe-hashes' " + (handlerHashes.length ? handlerHashes.join(" ") : "'none'"),
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self' data:",
    "connect-src 'self' http://127.0.0.1:8000",
    "worker-src 'self' blob:",
    "media-src 'self' blob:",
    "manifest-src 'self'",
  ];

  return directives.join("; ");
}
