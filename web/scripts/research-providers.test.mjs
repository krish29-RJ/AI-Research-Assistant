import assert from "node:assert/strict";
import test, { afterEach } from "node:test";
import { searchAcademic } from "../src/research-providers.mjs";

const originalFetch = globalThis.fetch;
afterEach(() => { globalThis.fetch = originalFetch; });

function okJson(data) {
  return { ok: true, status: 200, headers: { get: () => null }, json: async () => data };
}

test("academic search sends the exact query only to enabled CORS providers", async () => {
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url: new URL(url), options });
    if (new URL(url).hostname === "api.crossref.org") {
      return okJson({ message: { items: [{
        DOI: "10.1000/example.1", title: ["Crossref paper"], author: [{ given: "Ada", family: "Lovelace" }],
        "published-print": { "date-parts": [[2025]] }, URL: "https://doi.org/10.1000/example.1",
      }] } });
    }
    return okJson({ results: [{
      id: "https://openalex.org/W1", doi: "https://doi.org/10.1000/example.1",
      title: "Duplicate paper", publication_year: 2025, abstract_inverted_index: {},
    }] });
  };
  const query = "exact approved research question";
  const result = await searchAcademic(query, { sources: { crossref: true, openAlex: true } });
  assert.equal(calls.length, 2);
  assert.ok(calls.every(({ options }) => options.method === "GET" && options.mode === "cors" && options.credentials === "omit" && options.referrerPolicy === "no-referrer"));
  assert.ok(calls.every(({ url }) => ["api.crossref.org", "api.openalex.org"].includes(url.hostname)));
  assert.ok(calls.every(({ url }) => url.searchParams.get("query.bibliographic") === query || url.searchParams.get("search") === query));
  assert.equal(result.papers.length, 1);
  assert.match(result.notices.join(" "), /arXiv.*CORS/i);
});

test("disabled providers receive no request and an empty query is rejected", async () => {
  let calls = 0;
  globalThis.fetch = async () => { calls += 1; return okJson({}); };
  const result = await searchAcademic("topic", { sources: { crossref: false, openAlex: false } });
  assert.equal(calls, 0);
  assert.match(result.notices[0], /No academic metadata providers are enabled/);
  await assert.rejects(searchAcademic("   "), /research question/i);
  await assert.rejects(searchAcademic("x".repeat(1201)), /1,200 characters/i);
});

test("aborted academic research stops before sending a request", async () => {
  let calls = 0;
  globalThis.fetch = async () => { calls += 1; return okJson({}); };
  const controller = new AbortController();
  controller.abort();
  await assert.rejects(searchAcademic("topic", { signal: controller.signal }), { name: "AbortError" });
  assert.equal(calls, 0);
});

test("provider quota exhaustion is reported without switching to a paid service", async () => {
  let calls = 0;
  const hosts = new Set();
  globalThis.fetch = async (url) => {
    calls += 1;
    hosts.add(new URL(url).hostname);
    return { ok: false, status: 429, headers: { get: () => "0.001" } };
  };
  const result = await searchAcademic("topic", { sources: { crossref: true, openAlex: false } });
  assert.equal(calls, 3);
  assert.deepEqual([...hosts], ["api.crossref.org"]);
  assert.match(result.notices.join(" "), /rate limit reached|HTTP 429/i);
  assert.equal(hosts.has("api.openai.com"), false);
});

test("sequential subtask searches respect per-provider request spacing", async () => {
  const times = new Map();
  globalThis.fetch = async (url) => {
    const host = new URL(url).hostname;
    if (!times.has(host)) times.set(host, []);
    times.get(host).push(Date.now());
    return host === "api.crossref.org"
      ? okJson({ message: { items: [] } })
      : okJson({ results: [] });
  };
  await searchAcademic("subtask one", { sources: { crossref: true, openAlex: true } });
  await searchAcademic("subtask two", { sources: { crossref: true, openAlex: true } });
  for (const host of ["api.crossref.org", "api.openalex.org"]) {
    assert.equal(times.get(host)?.length, 2);
    assert.ok(times.get(host)[1] - times.get(host)[0] >= 1000, host + " requests were too close together.");
  }
});
