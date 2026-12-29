import assert from "node:assert/strict";
import test from "node:test";
import { PDFDocument } from "pdf-lib";
import { createHtmlReport, createPdfReportBytes } from "../src/report-export.mjs";

test("HTML export renders formatted report content and rejects unsafe markup and links", () => {
  const html = createHtmlReport({
    topic: 'Research <script>alert("x")</script>',
    mode: "Online",
    createdAt: Date.now(),
    summary: "**Safe** summary text.",
    claims: ["A supported claim [S1]."],
    supportChecks: [{ claim: "A supported claim [S1].", sourceId: "S1", sourceType: "paper", sourceTitle: "Example source", quote: "The proposed strategy improves critical-load supply under variable solar generation." }],
    findings: ["A finding with [unsafe](javascript:alert(1))."],
    papers: [{ title: "Example source", authors: ["Ada Lovelace"], year: 2025, venue: "Journal", doi: "10.1000/example.1", url: "https://doi.org/10.1000/example.1" }],
    passages: [],
    disagreements: [],
    conflicts: [],
    limitations: ["<img src=x onerror=alert(1)> is plain text."],
    plan: [],
  });
  assert.match(html, /<h1>Research &lt;script&gt;/);
  assert.match(html, /<h2>Executive summary<\/h2>/);
  assert.match(html, /<strong>Safe<\/strong>/);
  assert.match(html, /AI claim support checks/);
  assert.match(html, /The proposed strategy improves critical-load supply under variable solar generation/);
  assert.match(html, /<ul>/);
  assert.match(html, /<ol>/);
  assert.match(html, /<a href="https:\/\/doi\.org\/10\.1000\/example\.1"/);
  assert.doesNotMatch(html, /<script>/i);
  assert.doesNotMatch(html, /<img[^>]*onerror=/i);
  assert.doesNotMatch(html, /href="javascript:/i);
  assert.doesNotMatch(html, /<pre>/i);
  assert.match(html, /&lt;img/);
});

test("PDF export produces a valid multi-page downloadable PDF with report content", async () => {
  const report = {
    topic: "A browser-only research export test",
    mode: "PDF-only",
    createdAt: Date.now(),
    summary: "This is an evidence-bounded summary.",
    claims: Array.from({ length: 12 }, (_, index) => "Claim " + (index + 1) + " is supported by the selected evidence [P1]."),
    findings: Array.from({ length: 100 }, (_, index) => "Evidence note " + (index + 1) + " preserves a reference to the source document."),
    papers: [{ title: "Example paper", authors: ["Ada Lovelace"], year: 2025, doi: "10.1000/example.1", url: "https://doi.org/10.1000/example.1" }],
    passages: [{ document: "sample.pdf", page: 4, text: "A source passage used for the export test." }],
    disagreements: ["The studies report different outcome estimates."],
    conflicts: [],
    limitations: ["This is a formatting test, not scientific evidence."],
  };
  const bytes = await createPdfReportBytes(report);
  assert.equal(new TextDecoder().decode(bytes.slice(0, 5)), "%PDF-");
  const parsed = await PDFDocument.load(bytes);
  assert.ok(parsed.getPageCount() > 1);
  assert.ok(bytes.byteLength > 2000);
});
