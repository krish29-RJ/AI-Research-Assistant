import assert from "node:assert/strict";
import test from "node:test";
import {
  assessClaim, createResearchPlan, deduplicatePapers, detectPotentialConflicts, escapeHtml,
  isValidDoi, makeMarkdownReport, normalizeCrossrefWork, normalizeOpenAlexWork, normalizeText, parseSynthesis,
  rankPapers, rankPassages, safeHttpUrl, splitPageIntoChunks, validateSupportExcerpt,
} from "../src/research-core.mjs";

test("normalization and research planning reject empty queries", () => {
  assert.equal(normalizeText("  Retrieval-Augmented   Generation! "), "Retrieval-Augmented Generation!");
  const plan = createResearchPlan("How does retrieval augmented generation reduce hallucinations?", "online");
  assert.equal(plan.length, 3);
  assert.ok(plan.every((task) => task.title && task.detail));
  assert.throws(() => createResearchPlan("   ", "online"), /research question/i);
});

test("research plan focuses on content terms rather than question filler", () => {
  const plan = createResearchPlan("What evidence does this document provide about retrieval augmented generation and factual grounding?", "pdf");
  assert.match(plan[1].detail, /evidence, retrieval, augmented, generation/);
  assert.doesNotMatch(plan[1].detail, /does|document|provide|about/);
});

test("DOI validation and safe URL handling reject unsafe metadata", () => {
  assert.equal(isValidDoi("10.1000/xyz.123"), true);
  assert.equal(isValidDoi("https://doi.org/10.1000/xyz.123"), false);
  assert.equal(safeHttpUrl("https://doi.org/10.1000/xyz.123"), "https://doi.org/10.1000/xyz.123");
  assert.equal(safeHttpUrl("javascript:alert(1)"), "");
  assert.equal(safeHttpUrl("file:///etc/passwd"), "");
  assert.equal(safeHttpUrl("https://user:pass@example.org/paper"), "");
});

test("PDF chunks retain source document, page number and stable document ID", () => {
  const text = "This is a sufficiently long paragraph about retrieval augmented generation and academic evidence. ".repeat(25);
  const chunks = splitPageIntoChunks(text, 7, "paper.pdf", 300, "doc-123");
  assert.ok(chunks.length > 1);
  assert.ok(chunks.every((chunk) => chunk.page === 7 && chunk.document === "paper.pdf" && chunk.documentId === "doc-123"));
});

test("BM25 passage ranking preserves page-aware evidence", () => {
  const passages = [
    { document: "paper-a.pdf", page: 2, text: "Retrieval augmented generation grounds language model answers in retrieved evidence." },
    { document: "paper-b.pdf", page: 8, text: "Classical image segmentation uses thresholding and edge detection." },
    { document: "paper-c.pdf", page: 4, text: "Retrieval augmented generation combines search with language model generation." },
  ];
  const ranked = rankPassages("retrieval augmented generation language model", passages, 2);
  assert.equal(ranked.length, 2);
  assert.ok(ranked.every((item) => item.score > 0));
  assert.ok(ranked.some((item) => item.page === 2));
});

test("Crossref records validate DOI, author and metadata fields", () => {
  const work = normalizeCrossrefWork({
    DOI: "10.1000/xyz.123", title: ["A Research Paper"], author: [{ given: "Ada", family: "Lovelace" }],
    "published-print": { "date-parts": [[2025, 4, 1]] }, "container-title": ["Journal of Tests"],
    abstract: "<jats:p>Evidence based research.</jats:p>", URL: "https://doi.org/10.1000/xyz.123",
  });
  assert.equal(work.title, "A Research Paper");
  assert.equal(work.doi, "10.1000/xyz.123");
  assert.equal(work.year, 2025);
  assert.equal(work.authors[0], "Ada Lovelace");
  assert.match(work.abstract, /Evidence based research/);
  assert.equal(work.provider, "Crossref");
});

test("OpenAlex abstract inverted index is reconstructed and DOI validated", () => {
  const work = normalizeOpenAlexWork({
    id: "https://openalex.org/W123", doi: "https://doi.org/10.1000/xyz.123",
    title: "Open scholarly record", publication_year: 2024,
    authorships: [{ author: { display_name: "Grace Hopper" } }],
    primary_location: { landing_page_url: "https://example.org/paper", source: { display_name: "Journal" } },
    abstract_inverted_index: { "Evidence": [0], "supports": [1], "research": [2] },
  });
  assert.equal(work.doi, "10.1000/xyz.123");
  assert.match(work.abstract, /Evidence supports research/);
  assert.equal(work.authors[0], "Grace Hopper");
});

test("academic papers are relevance-ranked using title and abstract matches", () => {
  const ranked = rankPapers("retrieval augmented generation", [
    { title: "Image segmentation methods", abstract: "Thresholding and edges." },
    { title: "Retrieval augmented generation", abstract: "Language model grounding." },
    { title: "Language models", abstract: "Retrieval augmented generation combines search and synthesis." },
  ]);
  assert.equal(ranked[0].title, "Retrieval augmented generation");
  assert.ok(ranked[0].relevanceScore > ranked[1].relevanceScore);
});

test("duplicate papers are removed by DOI and normalized title", () => {
  const papers = [
    { title: "A Study", doi: "10.1000/ABC" },
    { title: "Different title", doi: "10.1000/abc" },
    { title: "A Study", doi: "" },
  ];
  assert.equal(deduplicatePapers(papers).length, 2);
});

test("claim assessment reports text overlap without claiming scientific proof", () => {
  const evidence = [{ title: "Paper", text: "Retrieval augmented generation can improve factual grounding." }];
  const result = assessClaim("Retrieval augmented generation improves factual grounding", evidence);
  assert.equal(result.status, "One textual match");
  assert.equal(result.supporting.length, 1);
});

test("support checks require an exact short excerpt from the cited source and reject unsupported polarity", () => {
  const evidence = [{
    id: "S1",
    kind: "paper",
    title: "Study",
    text: "The proposed strategy improves critical-load supply under variable solar generation and battery energy storage constraints.",
  }];
  const claim = "The strategy improves critical-load supply under variable solar generation. [S1]";
  const check = {
    verdict: "supported",
    source_id: "S1",
    quote: "The proposed strategy improves critical-load supply under variable solar generation and battery energy storage constraints.",
  };
  const result = validateSupportExcerpt(claim, check, evidence);
  assert.equal(result.sourceId, "S1");
  assert.equal(result.sourceType, "paper");
  assert.equal(result.quote, check.quote);
  assert.equal(validateSupportExcerpt(claim, { ...check, source_id: "S2" }, evidence), null);
  assert.equal(validateSupportExcerpt(claim, { ...check, verdict: "insufficient" }, evidence), null);
  assert.equal(validateSupportExcerpt(claim, { ...check, quote: "A paraphrase that does not occur in the source text at all" }, evidence), null);
  assert.equal(validateSupportExcerpt(claim, check, evidence, ["S1"]), null);
});

test("support excerpts reject broad claims that exceed the exact quoted passage", () => {
  const evidence = [{
    id: "S1",
    kind: "paper",
    title: "Grid-scale battery storage",
    text: "With its massive electrical energy storage and distribution capabilities, BESS contributes to the grid's ability to balance supply and demand.",
  }];
  const quote = "With its massive electrical energy storage and distribution capabilities, BESS contributes to the grid's ability to balance supply and demand.";
  const broad = "Grid-scale BESS integration balances supply and demand for power system reliability. [S1]";
  const narrow = "Grid-scale BESS contributes to balancing supply and demand. [S1]";
  assert.equal(validateSupportExcerpt(broad, { verdict: "supported", source_id: "S1", quote }, evidence), null);
  assert.ok(validateSupportExcerpt(narrow, { verdict: "supported", source_id: "S1", quote }, evidence));
});

test("support checks reject a negative claim when the exact excerpt contains no negative evidence", () => {
  const evidence = [{
    id: "S1",
    kind: "paper",
    title: "Study",
    text: "The study formulates operation as a Markov decision process and proposes a soft actor critic strategy to manage uncertainty.",
  }];
  const claim = "Markov decision processes inadequately manage uncertainty in BESS operation. [S1]";
  const check = {
    verdict: "supported",
    source_id: "S1",
    quote: "formulates operation as a Markov decision process and proposes a soft actor critic strategy",
  };
  assert.equal(validateSupportExcerpt(claim, check, evidence), null);
});

test("Markdown reports include exact source excerpts for locally checked AI claims", () => {
  const markdown = makeMarkdownReport({
    topic: "Solar and battery reliability",
    mode: "Online",
    createdAt: Date.now(),
    summary: "A supported finding [S1].",
    claims: ["A supported finding [S1]."],
    supportChecks: [{
      claim: "A supported finding [S1].",
      sourceId: "S1",
      sourceType: "paper",
      sourceTitle: "Example study",
      quote: "The proposed strategy improves critical-load supply under variable solar generation.",
    }],
    plan: [],
    findings: [],
    papers: [],
    passages: [],
    disagreements: [],
    conflicts: [],
    limitations: [],
  });
  assert.match(markdown, /AI claim support checks \(heuristic\)/);
  assert.match(markdown, /exact excerpt \(S1\)/);
  assert.match(markdown, /The proposed strategy improves critical-load supply under variable solar generation/);
});

test("potential contradiction detection labels opposing language as heuristic only", () => {
  const conflicts = detectPotentialConflicts([
    { title: "Study A", abstract: "The treatment significantly improved patient recovery and increased overall survival in the clinical cohort." },
    { title: "Study B", abstract: "The treatment significantly worsened patient recovery and decreased overall survival in the clinical cohort." },
  ]);
  assert.equal(conflicts.length, 1);
  assert.match(conflicts[0].note, /heuristic flag, not a verified scientific contradiction/i);
});

test("HTML escaping prevents report text from becoming markup", () => {
  assert.equal(escapeHtml("<script>alert('x')</script>"), "&lt;script&gt;alert(&#39;x&#39;)&lt;/script&gt;");
});

test("synthesis parser keeps only claims with valid evidence IDs", () => {
  const parsed = parseSynthesis("EXECUTIVE SUMMARY\nThe evidence suggests a cautious association.\nKEY CLAIMS\n- Retrieval grounding improved in the reported cohort [S1] [P2].\n- Unsupported claim [S99].\nPOTENTIAL DISAGREEMENTS\n- Outcomes differ across studies.\nLIMITATIONS\n- Abstract-only evidence is incomplete.", ["S1", "P2"]);
  assert.match(parsed.summary, /cautious association/);
  assert.equal(parsed.claims.length, 1);
  assert.match(parsed.claims[0], /\[S1\]/);
  assert.deepEqual(parsed.invalidCitations, ["S99"]);
  assert.match(parsed.disagreements[0], /differ across studies/);
  assert.match(parsed.limitations[0], /Abstract-only/);
});

test("synthesis parser accepts WebLLM JSON mode and rejects unknown or uncited claims", () => {
  const parsed = parseSynthesis(JSON.stringify({
    summary: ["Retrieval augmented generation combines retrieval and generation [P1]."],
    claims: ["The document describes retrieval augmented generation [P1].", "Uncited claim about all outcomes.", "Unknown source claim [P99]."],
    disagreements: ["Two studies report different estimates [S1] [S2]."],
    limitations: ["The PDF is a synthetic test document."],
  }), ["P1", "S1", "S2"]);
  assert.match(parsed.summary, /\[P1\]/);
  assert.equal(parsed.claims.length, 1);
  assert.match(parsed.claims[0], /retrieval augmented generation/);
  assert.deepEqual(parsed.invalidCitations, ["P99"]);
  assert.match(parsed.disagreements[0], /different estimates/);
  assert.match(parsed.limitations[0], /synthetic test/);
});

test("truncated JSON synthesis is rejected instead of shown as report text", () => {
  const parsed = parseSynthesis('{"summary":["Incomplete sentence [S1]', ["S1"]);
  assert.equal(parsed.summary, "");
  assert.equal(parsed.claims.length, 0);
  assert.match(parsed.limitations.join(" "), /incomplete or invalid JSON/);
});

test("synthesis parser recognizes bracketed headings and does not promote uncited model text to claims", () => {
  const parsed = parseSynthesis("[EXECUTIVE SUMMARY]\nThis document discusses retrieval evidence without a citation.\n[KEY CLAIMS]\n1. RAG improves all outcomes.\n[ P O T E N T I A L ]\n[PTN] P1: [P2]\n[LIMITATIONS]\nAbstract-only evidence is incomplete.", ["P1", "P2"]);
  assert.match(parsed.summary, /without a citation/);
  assert.equal(parsed.claims.length, 0);
  assert.match(parsed.limitations.join(" "), /Abstract-only/);
});

test("Markdown report retains source metadata and exact PDF page references", () => {
  const markdown = makeMarkdownReport({
    topic: "Retrieval augmented generation",
    mode: "Hybrid",
    createdAt: 1797619200000,
    summary: "Evidence-bounded summary.",
    plan: [{ title: "Core question", status: "completed", resultCount: 2, query: "retrieval augmented generation" }],
    findings: ["Finding one [S1]."], claims: ["A cited claim [S1]."], disagreements: ["Studies reported different outcomes."],
    papers: [{ title: "Research paper", authors: ["Ada Lovelace"], year: 2025, doi: "10.1000/xyz.123", url: "https://doi.org/10.1000/xyz.123" }],
    passages: [{ document: "private.pdf", page: 7, text: "Relevant passage." }],
    conflicts: [],
    limitations: ["Metadata is not full-text verification."],
  });
  assert.match(markdown, /private\.pdf, p\. 7/);
  assert.match(markdown, /10\.1000\/xyz\.123/);
  assert.match(markdown, /Metadata is not full-text verification/);
  assert.match(markdown, /Research plan and execution/);
  assert.match(markdown, /Core question/);
  assert.match(markdown, /retrieval augmented generation/);
  assert.match(markdown, /AI-generated claims/);
  assert.match(markdown, /A cited claim \[S1\]/);
  assert.match(markdown, /Studies reported different outcomes/);
});
