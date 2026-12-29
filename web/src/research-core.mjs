const STOP_WORDS = new Set("a an and are as at be by do does did for from has have how in into is it of on or about that the their this to was were what when where which with document documents provide provides paper papers study studies".split(" "));
const OPPOSITES = [["increase", "decrease"], ["higher", "lower"], ["positive", "negative"], ["effective", "ineffective"], ["improve", "worsen"], ["significant", "insignificant"]];

export function normalizeText(value = "") {
  return String(value).normalize("NFKC").replace(/\s+/g, " ").trim();
}

function tokens(value = "") {
  return normalizeText(value).toLowerCase().match(/[\p{L}\p{N}]{3,}/gu)?.filter(term => !STOP_WORDS.has(term)) || [];
}

export function safeHttpUrl(value) {
  try {
    const url = new URL(String(value));
    if (!["https:", "http:"].includes(url.protocol) || url.username || url.password) return "";
    return url.href;
  } catch {
    return "";
  }
}

export function escapeHtml(value = "") {
  return String(value).replace(/[&<>"']/g, char => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);
}

export function isValidDoi(value) {
  return /^10\.\d{4,9}\/[\w.()/:;-]+$/i.test(String(value || "").trim());
}

export function createResearchPlan(topic, mode) {
  const clean = normalizeText(topic);
  if (!clean) throw new Error("Enter a research question first.");
  const terms = [...new Set(tokens(clean))].slice(0, 8);
  return [
    { id: "scope", title: "Define the research scope", detail: "Identify the core concepts and boundaries for: " + clean },
    { id: "retrieve", title: mode === "pdf" ? "Retrieve relevant PDF passages" : "Retrieve academic literature", detail: "Search for evidence related to " + terms.slice(0, 6).join(", ") },
    { id: "synthesize", title: "Organize and assess evidence", detail: "Compare source findings, limitations and possible disagreements." },
  ];
}

export function splitPageIntoChunks(pageText, pageNumber, documentName, maxLength = 1400, documentId = "") {
  const text = normalizeText(pageText);
  if (!text) return [];
  const chunks = [];
  const overlap = 140;
  for (let start = 0; start < text.length; start += maxLength - overlap) {
    const excerpt = text.slice(start, start + maxLength).trim();
    if (excerpt.length >= 35) chunks.push({ text: excerpt, page: pageNumber, document: documentName, documentId });
  }
  return chunks;
}

export function rankPassages(query, passages, limit = 12) {
  const queryTerms = [...new Set(tokens(query))];
  if (!queryTerms.length) return [];
  const docs = passages.map(passage => ({ ...passage, terms: tokens(passage.text) }));
  const df = new Map(queryTerms.map(term => [term, docs.filter(doc => doc.terms.includes(term)).length]));
  const avgLength = docs.reduce((sum, doc) => sum + doc.terms.length, 0) / Math.max(1, docs.length);
  return docs.map(doc => {
    let score = 0;
    for (const term of queryTerms) {
      const tf = doc.terms.filter(word => word === term).length;
      if (!tf) continue;
      const frequency = df.get(term) || 0;
      const idf = Math.log(1 + (docs.length - frequency + 0.5) / (frequency + 0.5));
      score += idf * (tf * 2.2) / (tf + 1.2 * (0.25 + 0.75 * doc.terms.length / Math.max(1, avgLength)));
    }
    return { ...doc, score };
  }).filter(doc => doc.score > 0).sort((a, b) => b.score - a.score).slice(0, limit).map(doc => { const result = { ...doc }; delete result.terms; return result; });
}

function abstractText(value) {
  return normalizeText(String(value || "").replace(/<[^>]*>/g, " ").replace(/&nbsp;/gi, " ").replace(/&amp;/gi, "&").replace(/&lt;/gi, "<").replace(/&gt;/gi, ">"));
}

export function normalizeCrossrefWork(work) {
  const title = normalizeText(work?.title?.[0] || "");
  if (!title) return null;
  const rawDoi = String(work.DOI || "").replace(/^https?:\/\/(dx\.)?doi\.org\//i, "").trim();
  const doi = isValidDoi(rawDoi) ? rawDoi : "";
  const url = doi ? "https://doi.org/" + encodeURIComponent(doi).replace(/%2F/gi, "/") : safeHttpUrl(work.URL);
  const dateParts = work["published-print"]?.["date-parts"]?.[0] || work["published-online"]?.["date-parts"]?.[0] || work.created?.["date-parts"]?.[0] || [];
  return {
    id: doi ? "doi:" + doi.toLowerCase() : "title:" + title.toLowerCase(),
    title,
    authors: (work.author || []).slice(0, 8).map(author => [author.given, author.family].filter(Boolean).join(" ")).filter(Boolean),
    year: Number(dateParts[0]) || null,
    venue: normalizeText(work["container-title"]?.[0] || work.publisher || ""),
    abstract: abstractText(work.abstract).slice(0, 4000),
    doi,
    url,
    provider: "Crossref",
    type: work.type || "unknown",
  };
}

function reconstructAbstract(index) {
  if (!index || typeof index !== "object") return "";
  const words = [];
  for (const [word, positions] of Object.entries(index)) {
    if (!Array.isArray(positions)) continue;
    for (const position of positions) if (Number.isInteger(position) && position >= 0 && position < 30000) words[position] = word;
  }
  return normalizeText(words.filter(Boolean).join(" ")).slice(0, 4000);
}

export function normalizeOpenAlexWork(work) {
  const title = normalizeText(work?.title || "");
  if (!title) return null;
  const rawDoi = String(work.doi || "").replace(/^https?:\/\/(dx\.)?doi\.org\//i, "").trim();
  const doi = isValidDoi(rawDoi) ? rawDoi : "";
  const landing = work.primary_location?.landing_page_url || work.primary_location?.source?.homepage_url || "";
  return {
    id: doi ? "doi:" + doi.toLowerCase() : String(work.id || "title:" + title.toLowerCase()),
    title,
    authors: (work.authorships || []).slice(0, 8).map(entry => entry.author?.display_name).filter(Boolean),
    year: Number(work.publication_year) || null,
    venue: normalizeText(work.primary_location?.source?.display_name || ""),
    abstract: reconstructAbstract(work.abstract_inverted_index),
    doi,
    url: doi ? "https://doi.org/" + encodeURIComponent(doi).replace(/%2F/gi, "/") : safeHttpUrl(landing),
    provider: "OpenAlex",
    type: work.type || "unknown",
  };
}

export function rankPapers(query, papers, limit = 12) {
  const terms = [...new Set(String(query || "").toLowerCase().match(/[a-z0-9]{2,}/g) || [])];
  if (!terms.length) return papers.slice(0, limit);
  return papers.map(paper => {
    const title = String(paper.title || "").toLowerCase();
    const abstract = String(paper.abstract || "").toLowerCase();
    const titleHits = terms.filter(term => title.includes(term)).length;
    const abstractHits = terms.filter(term => abstract.includes(term)).length;
    const relevanceScore = (titleHits / terms.length) * 3 + (abstractHits / terms.length);
    return { ...paper, relevanceScore };
  }).sort((a, b) => b.relevanceScore - a.relevanceScore || (b.year || 0) - (a.year || 0)).slice(0, limit);
}

export function deduplicatePapers(papers) {
  const seen = new Set();
  return papers.filter(paper => {
    const key = paper.doi ? "doi:" + paper.doi.toLowerCase() : "title:" + normalizeText(paper.title).toLowerCase();
    if (!key || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

export function assessClaim(claim, evidence) {
  const terms = [...new Set(tokens(claim))];
  if (!terms.length) return { status: "Not assessed", supporting: [] };
  const matches = evidence.map(item => {
    const text = normalizeText(item.text || item.abstract || "").toLowerCase();
    const overlap = terms.filter(term => text.includes(term)).length / terms.length;
    return { item, overlap };
  }).filter(match => match.overlap >= 0.2).sort((a, b) => b.overlap - a.overlap);
  return {
    status: matches.length >= 2 ? "Multiple textual matches" : matches.length === 1 ? "One textual match" : "No close textual match",
    supporting: matches.slice(0, 3).map(match => match.item),
  };
}

const SUPPORT_NEGATION_GROUP = new Set([
  "not", "no", "never", "without", "inadequate", "inadequately", "insufficient", "insufficiently",
  "poorly", "fail", "fails", "failed", "failure", "unable", "cannot", "ineffective", "ineffectively", "worse",
]);
const SUPPORT_POSITIVE_GROUP = new Set([
  "improve", "improves", "improved", "improving", "enhance", "enhances", "enhanced", "enhancing",
  "robust", "reliable", "reliability", "better", "contribute", "contributes", "contributed", "support", "supports", "supported", "maintain", "maintains", "maintained",
]);

export function validateSupportExcerpt(claim, check, evidence, usedSourceIds = []) {
  const claimText = String(claim || "");
  const citedIds = [...claimText.matchAll(/\[(S\d+|P\d+)\]/g)].map(match => match[1]);
  const sourceId = String(check?.source_id || check?.sourceId || "");
  if (!citedIds.includes(sourceId) || usedSourceIds.includes(sourceId)) return null;
  if (String(check?.verdict || "").toLowerCase() !== "supported") return null;
  const source = evidence.find(item => item.id === sourceId && String(item.text || "").trim());
  if (!source) return null;
  const quote = String(check?.quote || "").trim().replace(/^["“”']+|["“”']+$/g, "");
  const wordCount = quote.split(/\s+/).filter(Boolean).length;
  if (wordCount < 8 || wordCount > 25) return null;
  const normalizeQuote = value => normalizeText(String(value || "")).toLowerCase();
  const normalizedQuote = normalizeQuote(quote);
  const normalizedSource = normalizeQuote(source.text);
  if (!normalizedQuote || !normalizedSource.includes(normalizedQuote)) return null;
  const claimBody = claimText.replace(/\[(?:S|P)\d+\]/g, "");
  if (tokens(claimBody).length < 5) return null;
  const claimWords = new Set((normalizeQuote(claimBody).match(/[a-z0-9]+/g) || []));
  const quoteWords = new Set((normalizedQuote.match(/[a-z0-9]+/g) || []));
  if ([...claimWords].some(word => SUPPORT_NEGATION_GROUP.has(word)) &&
      ![...quoteWords].some(word => SUPPORT_NEGATION_GROUP.has(word))) return null;
  if ([...claimWords].some(word => SUPPORT_POSITIVE_GROUP.has(word)) &&
      ![...quoteWords].some(word => SUPPORT_POSITIVE_GROUP.has(word))) return null;
  const distinctive = [...claimWords].filter(word => word.length >= 4);
  const overlap = distinctive.filter(word => quoteWords.has(word)).length / Math.max(1, distinctive.length);
  if (overlap < 0.55) return null;
  return {
    sourceId,
    sourceType: source.kind,
    sourceTitle: source.title,
    document: source.document,
    page: source.page,
    quote,
    status: "AI support check passed · exact excerpt matched (heuristic)",
  };
}

export function detectPotentialConflicts(papers) {
  const candidates = papers.filter(paper => paper.abstract).slice(0, 14);
  const conflicts = [];
  for (let i = 0; i < candidates.length; i += 1) {
    for (let j = i + 1; j < candidates.length; j += 1) {
      const leftText = normalizeText(candidates[i].abstract).toLowerCase();
      const rightText = normalizeText(candidates[j].abstract).toLowerCase();
      const left = new Set(tokens(leftText));
      const right = new Set(tokens(rightText));
      const overlap = [...left].filter(term => right.has(term)).length / Math.max(1, Math.min(left.size, right.size));
      const opposing = OPPOSITES.some(([a, b]) => (leftText.includes(a) && rightText.includes(b)) || (leftText.includes(b) && rightText.includes(a)));
      if (overlap >= 0.2 && opposing) conflicts.push({
        left: candidates[i], right: candidates[j],
        note: "The abstracts share topic vocabulary but contain potentially opposing outcome language. This is a heuristic flag, not a verified scientific contradiction.",
      });
    }
  }
  return conflicts.slice(0, 5);
}

export function parseSynthesis(output, allowedIds = []) {
  const allowed = new Set(allowedIds);
  const invalidCitations = [];
  const validClaim = line => {
    const markers = [...line.matchAll(/\[(S\d+|P\d+)\]/g)].map(match => match[1]);
    const invalid = markers.filter(id => !allowed.has(id));
    if (invalid.length) invalidCitations.push(...invalid);
    return markers.length > 0 && invalid.length === 0;
  };
  const raw = String(output || "").trim();
  try {
    const first = raw.indexOf("{");
    const last = raw.lastIndexOf("}");
    if (first >= 0 && last > first) {
      const data = JSON.parse(raw.slice(first, last + 1));
      if (data && typeof data === "object" && !Array.isArray(data)) {
        const summaryItems = Array.isArray(data.summary) ? data.summary : [data.summary].filter(Boolean);
        const claimItems = Array.isArray(data.claims) ? data.claims : [];
        return {
          summary: summaryItems.filter(item => typeof item === "string").join(" ").trim(),
          claims: claimItems.filter(item => typeof item === "string" && validClaim(item)).slice(0, 5),
          disagreements: (Array.isArray(data.disagreements) ? data.disagreements : []).filter(item => typeof item === "string").slice(0, 5),
          limitations: (Array.isArray(data.limitations) ? data.limitations : []).filter(item => typeof item === "string").slice(0, 6),
          invalidCitations: [...new Set(invalidCitations)],
        };
      }
    }
  } catch {
    if (raw.includes("{")) {
      return { summary: "", claims: [], disagreements: [], limitations: ["The local model returned incomplete or invalid JSON; no AI claims were displayed."], invalidCitations: [] };
    }
    // Fall through to the plain-text parser for models that ignore JSON mode.
  }
  if (raw.includes("{") && raw.indexOf("}") <= raw.indexOf("{")) {
    return { summary: "", claims: [], disagreements: [], limitations: ["The local model returned incomplete or invalid JSON; no AI claims were displayed."], invalidCitations: [] };
  }

  const sections = { summary: [], claims: [], disagreements: [], limitations: [] };
  let current = "summary";
  let foundHeading = false;
  const lines = raw.split(/\r?\n/);
  for (const rawLine of lines) {
    const line = rawLine.trim();
    if (!line) continue;
    const heading = line.replace(/^#{1,4}\s*/, "").replace(/^\[([^\]]+)\]$/, "$1").replace(/[:*]+$/, "").trim().toUpperCase();
    if (/^EXECUTIVE SUMMARY$|^SUMMARY$/.test(heading)) { current = "summary"; foundHeading = true; continue; }
    if (/^KEY CLAIMS$|^CLAIMS$|^KEY FINDINGS$/.test(heading)) { current = "claims"; foundHeading = true; continue; }
    if (/^POTENTIAL DISAGREEMENTS$|^DISAGREEMENTS$/.test(heading)) { current = "disagreements"; foundHeading = true; continue; }
    if (/^LIMITATIONS$/.test(heading)) { current = "limitations"; foundHeading = true; continue; }
    sections[current].push(line);
  }
  const clean = line => line.replace(/^(?:[-*•]|\d+[.)])\s*/, "").trim();
  let claimLines = sections.claims.filter(line => /^(?:[-*•]|\d+[.)])\s+/.test(line)).map(clean).filter(Boolean);
  if (!claimLines.length && !foundHeading) claimLines = lines.filter(line => /^(?:[-*•]|\d+[.)])\s+/.test(line) && /\[(?:S|P)\d+\]/.test(line)).map(clean);
  const claims = claimLines.filter(validClaim);
  const summary = sections.summary.join(" ").trim() ||
    (foundHeading ? "No separate executive summary was returned. Review the evidence-linked claims below." : raw);
  return {
    summary,
    claims: claims.slice(0, 5),
    disagreements: sections.disagreements.map(clean).filter(Boolean).slice(0, 5),
    limitations: sections.limitations.map(clean).filter(Boolean).slice(0, 6),
    invalidCitations: [...new Set(invalidCitations)],
  };
}

export function makeMarkdownReport(report) {
  const lines = [
    "# " + report.topic, "",
    "Generated: " + new Date(report.createdAt).toLocaleString(),
    "Mode: " + report.mode, "",
    "## Research plan and execution", "",
    ...(report.plan || []).map((task, index) => (index + 1) + ". **" + task.title + "** — " + task.status + " (" + (task.resultCount || 0) + " result(s)). Query: " + task.query), "",
    "## Executive summary", "", report.summary || "No AI summary was generated; see source records and evidence below.", "",
    "## AI-generated claims", "", ...(report.claims || []).map(claim => "- " + claim), "",
    "## AI claim support checks (heuristic)", "",
    ...(report.supportChecks || []).map(check => "- **" + check.claim + "** — exact excerpt (" + check.sourceId + "): “" + check.quote + "” — " + (check.sourceType === "pdf" ? check.document + ", page " + check.page : check.sourceTitle) + (check.corrected ? " — narrowed to match the exact source evidence" : "")),
    "",
    "## Evidence notes", "", ...(report.findings || []).map(finding => "- " + finding), "",
    "## Academic sources", "",
    ...(report.papers || []).map((paper, index) => {
      const authors = paper.authors?.length ? paper.authors.join(", ") : "Author information unavailable";
      return (index + 1) + ". **" + paper.title + "** — " + authors + (paper.year ? " (" + paper.year + ")" : "") + ". " + (paper.venue || paper.provider) + ". " + (paper.doi ? "DOI: " + paper.doi + ". " : "") + (paper.url || "");
    }), "",
    "## PDF evidence", "",
    ...(report.passages || []).map((passage, index) => (index + 1) + ". [" + passage.document + ", p. " + passage.page + "] " + passage.text), "",
    "## AI-noted disagreements (unverified)", "", ...(report.disagreements || []).map(item => "- " + item), "",
    "## Potential contradictions", "",
    ...(report.conflicts || []).map(conflict => "- " + conflict.left.title + " vs. " + conflict.right.title + ": " + conflict.note), "",
    "## Limitations", "",
    ...(report.limitations || ["Metadata records and keyword overlap are not proof that a source supports a scientific claim. Verify full texts and methods before relying on findings."]),
  ];
  return lines.join("\n");
}
