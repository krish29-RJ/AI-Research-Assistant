import { deduplicatePapers, normalizeCrossrefWork, normalizeOpenAlexWork, rankPapers } from "./research-core.mjs";

const lastRequestAt = new Map();

function abortError() {
  return new DOMException("Research cancelled.", "AbortError");
}

function sleep(ms, signal) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(abortError());
    const finish = () => { signal?.removeEventListener("abort", onAbort); resolve(); };
    const onAbort = () => { clearTimeout(timer); signal?.removeEventListener("abort", onAbort); reject(abortError()); };
    const timer = setTimeout(finish, ms);
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

async function waitForSlot(provider, signal) {
  const wait = Math.max(0, 1100 - (Date.now() - (lastRequestAt.get(provider) || 0)));
  if (wait) await sleep(wait, signal);
  if (signal?.aborted) throw abortError();
  lastRequestAt.set(provider, Date.now());
}

async function fetchJson(url, provider, signal) {
  let lastError;
  for (let attempt = 0; attempt < 3; attempt += 1) {
    if (signal?.aborted) throw abortError();
    await waitForSlot(provider, signal);
    const controller = new AbortController();
    const abort = () => controller.abort();
    signal?.addEventListener("abort", abort, { once: true });
    const timeout = setTimeout(abort, 15000);
    try {
      const response = await fetch(url, {
        method: "GET",
        mode: "cors",
        credentials: "omit",
        cache: "no-store",
        referrerPolicy: "no-referrer",
        signal: controller.signal,
      });
      if (response.ok) return await response.json();
      if (response.status === 429 || response.status >= 500) {
        const retryAfter = Number(response.headers.get("Retry-After"));
        const wait = Number.isFinite(retryAfter) && retryAfter > 0 ? Math.min(retryAfter * 1000, 15000) : 800 * (2 ** attempt);
        if (attempt < 2) {
          await sleep(wait, signal);
          continue;
        }
        throw new Error(response.status === 429
          ? provider + " rate limit reached (HTTP 429). Try again later; no paid fallback is used."
          : provider + " is temporarily unavailable (HTTP " + response.status + ").");
      }
      throw new Error(provider + " request failed (HTTP " + response.status + ").");
    } catch (error) {
      if (signal?.aborted) throw abortError();
      lastError = error;
      if (error instanceof Error && /request failed \(HTTP 4\d{2}\)/.test(error.message) && !/HTTP 429/.test(error.message)) throw error;
      if (attempt < 2 && error?.name !== "AbortError") {
        await sleep(500 * (2 ** attempt), signal);
      }
    } finally {
      clearTimeout(timeout);
      signal?.removeEventListener("abort", abort);
    }
  }
  throw new Error(provider + " could not be reached from this browser (network or CORS restriction). " + (lastError?.message || ""));
}

async function searchCrossref(query, signal) {
  const params = new URLSearchParams({
    "query.bibliographic": query,
    rows: "12",
    select: "DOI,title,author,published-print,published-online,created,container-title,abstract,URL,type",
  });
  const data = await fetchJson("https://api.crossref.org/works?" + params.toString(), "Crossref", signal);
  return (data.message?.items || []).map(normalizeCrossrefWork).filter(Boolean);
}

async function searchOpenAlex(query, signal) {
  const params = new URLSearchParams({
    search: query,
    "per-page": "12",
    select: "id,doi,title,publication_year,authorships,primary_location,abstract_inverted_index,type",
  });
  const data = await fetchJson("https://api.openalex.org/works?" + params.toString(), "OpenAlex", signal);
  return (data.results || []).map(normalizeOpenAlexWork).filter(Boolean);
}

export async function searchAcademic(query, options = {}) {
  const cleanQuery = String(query || "").trim();
  if (!cleanQuery) throw new Error("Enter a research question before searching.");
  if (cleanQuery.length > 1200) throw new Error("Research questions must be 1,200 characters or fewer.");
  const sources = options.sources || { crossref: true, openAlex: true };
  const tasks = [];
  if (sources.crossref !== false) tasks.push(["Crossref", searchCrossref(cleanQuery, options.signal)]);
  if (sources.openAlex !== false) tasks.push(["OpenAlex", searchOpenAlex(cleanQuery, options.signal)]);
  if (!tasks.length) return { papers: [], notices: ["No academic metadata providers are enabled."] };
  const results = await Promise.allSettled(tasks.map(([, promise]) => promise));
  if (options.signal?.aborted) throw abortError();
  const papers = rankPapers(cleanQuery, deduplicatePapers(results.flatMap(result => result.status === "fulfilled" ? result.value : [])), 12);
  const notices = results.map((result, index) => {
    const provider = tasks[index][0];
    return result.status === "rejected"
      ? provider + " unavailable: " + (result.reason?.message || "request failed")
      : provider + ": " + result.value.length + " records";
  });
  notices.push("arXiv's public API is not queried from this browser because it does not currently provide browser CORS access. Use the direct arXiv search link instead.");
  return { papers, notices };
}
