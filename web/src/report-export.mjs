import { PDFDocument, StandardFonts, rgb } from "pdf-lib";
import { escapeHtml, makeMarkdownReport, safeHttpUrl } from "./research-core.mjs";

function renderInlineMarkdown(value) {
  const links = [];
  const withLinks = String(value ?? "").replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, (_match, label, url) => {
    const safeUrl = safeHttpUrl(url);
    if (!safeUrl) return label;
    const index = links.push('<a href="' + escapeHtml(safeUrl) + '" target="_blank" rel="noopener noreferrer">' + escapeHtml(label) + '</a>') - 1;
    return "@@ARA_LINK_" + index + "@@";
  });
  const withPlainLinks = withLinks.replace(/https?:\/\/[^\s<]+/g, (url) => {
    const trailing = (url.match(/[),.;!?]+$/) || [""])[0];
    const candidate = trailing ? url.slice(0, -trailing.length) : url;
    const safeUrl = safeHttpUrl(candidate);
    if (!safeUrl) return url;
    const index = links.push('<a href="' + escapeHtml(safeUrl) + '" target="_blank" rel="noopener noreferrer">' + escapeHtml(candidate) + '</a>') - 1;
    return "@@ARA_LINK_" + index + "@@" + trailing;
  });
  return escapeHtml(withPlainLinks)
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/\*([^*]+)\*/g, "<em>$1</em>")
    .replace(/\x60([^\x60]+)\x60/g, "<code>$1</code>")
    .replace(/@@ARA_LINK_(\d+)@@/g, (_match, index) => links[Number(index)] || "");
}

function markdownToSafeHtml(markdown) {
  const output = [];
  let listType = null;
  const closeList = () => {
    if (listType) output.push("</" + listType + ">");
    listType = null;
  };
  const openList = (type) => {
    if (listType === type) return;
    closeList();
    listType = type;
    output.push("<" + type + ">");
  };
  for (const rawLine of String(markdown ?? "").split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line) { closeList(); continue; }
    if (/^---+$/.test(line)) { closeList(); output.push("<hr>"); continue; }
    const heading = line.match(/^(#{1,3})\s+(.+)$/);
    if (heading) {
      closeList();
      const level = heading[1].length;
      output.push("<h" + level + ">" + renderInlineMarkdown(heading[2]) + "</h" + level + ">");
      continue;
    }
    const bullet = line.match(/^-\s+(.+)$/);
    if (bullet) { openList("ul"); output.push("<li>" + renderInlineMarkdown(bullet[1]) + "</li>"); continue; }
    const numbered = line.match(/^\d+\.\s+(.+)$/);
    if (numbered) { openList("ol"); output.push("<li>" + renderInlineMarkdown(numbered[1]) + "</li>"); continue; }
    closeList();
    output.push("<p>" + renderInlineMarkdown(line) + "</p>");
  }
  closeList();
  return output.join("\n");
}

export function createHtmlReport(report) {
  const title = escapeHtml(report?.topic || "Research report");
  const body = markdownToSafeHtml(makeMarkdownReport(report));
  return '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>' +
    title +
    '</title><style>:root{color-scheme:light}body{font:16px/1.65 system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;color:#1f2937;background:#f8fafc;max-width:920px;margin:40px auto;padding:0 20px}.report{background:#fff;border:1px solid #e2e8f0;border-radius:16px;padding:clamp(22px,5vw,48px);box-shadow:0 12px 40px rgba(15,23,42,.06)}h1{font-size:2rem;line-height:1.2;margin:0 0 24px}h2{font-size:1.35rem;margin:30px 0 10px}h3{font-size:1.1rem;margin:24px 0 8px}p{margin:10px 0}li{margin:6px 0;padding-left:4px}a{color:#1d4ed8;text-decoration:underline;text-underline-offset:2px}code{font-family:ui-monospace,monospace;background:#f1f5f9;padding:2px 5px;border-radius:4px}hr{border:0;border-top:1px solid #e2e8f0;margin:24px 0}@media print{body{background:#fff;margin:0;max-width:none;padding:0}.report{border:0;box-shadow:none;padding:0}}</style></head><body><main class="report">' +
    body + '</main></body></html>';
}

function ascii(value) {
  return String(value ?? "").replace(/[^\x20-\x7E]/g, "?");
}

export async function createPdfReportBytes(report) {
  const pdf = await PDFDocument.create();
  const regular = await pdf.embedFont(StandardFonts.Helvetica);
  const bold = await pdf.embedFont(StandardFonts.HelveticaBold);
  const pageSize = [595.28, 841.89];
  const margin = 42;
  const maxWidth = pageSize[0] - margin * 2;
  const pages = [];
  let page = pdf.addPage(pageSize);
  pages.push(page);
  let y = pageSize[1] - margin;

  const newPage = () => {
    page = pdf.addPage(pageSize);
    pages.push(page);
    y = pageSize[1] - margin;
  };

  const drawWrapped = (raw, options = {}) => {
    const size = options.size || 9;
    const font = options.bold ? bold : regular;
    const indent = options.indent || 0;
    const color = options.color || rgb(0.12, 0.15, 0.2);
    const available = maxWidth - indent;
    const words = ascii(raw).split(/\s+/).filter(Boolean);
    let current = "";
    const draw = (line) => {
      if (y < margin + size + 8) newPage();
      page.drawText(line, { x: margin + indent, y, size, font, color, maxWidth: available });
      y -= size + 4;
    };
    for (const word of words) {
      const candidate = current ? current + " " + word : word;
      if (font.widthOfTextAtSize(candidate, size) <= available) {
        current = candidate;
        continue;
      }
      if (current) draw(current);
      current = "";
      if (font.widthOfTextAtSize(word, size) <= available) {
        current = word;
      } else {
        let part = "";
        for (const character of word) {
          if (font.widthOfTextAtSize(part + character, size) > available && part) {
            draw(part);
            part = character;
          } else part += character;
        }
        current = part;
      }
    }
    if (current) draw(current);
  };

  for (const rawLine of makeMarkdownReport(report).split("\n")) {
    if (!rawLine.trim()) { y -= 5; continue; }
    if (rawLine.startsWith("# ")) {
      y -= 4;
      drawWrapped(rawLine.slice(2), { bold: true, size: 18, color: rgb(0.08, 0.12, 0.18) });
    } else if (rawLine.startsWith("## ")) {
      y -= 4;
      drawWrapped(rawLine.slice(3), { bold: true, size: 12, color: rgb(0.1, 0.2, 0.32) });
    } else if (rawLine.startsWith("### ")) {
      drawWrapped(rawLine.slice(4), { bold: true, size: 10 });
    } else if (rawLine.startsWith("- ")) {
      drawWrapped("• " + rawLine.slice(2), { indent: 8 });
    } else {
      drawWrapped(rawLine);
    }
  }

  pages.forEach((currentPage, index) => {
    currentPage.drawText("Page " + (index + 1) + " of " + pages.length, {
      x: pageSize[0] - margin - 70,
      y: 22,
      size: 8,
      font: regular,
      color: rgb(0.4, 0.43, 0.48),
    });
  });

  return pdf.save();
}
