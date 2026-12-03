"""Consistent, reader-facing research reports for Markdown, HTML and PDF."""

from __future__ import annotations

import html as html_lib
import os
import re
import time
from pathlib import Path
from urllib.parse import quote, urlsplit
from xml.sax.saxutils import escape as xml_escape

from core.relevance import is_substantive_evidence
from core.schemas import ResearchReport


def _resolve_pdf_font_files() -> dict[str, Path]:
    """Find a system font family that can render common Greek/scientific glyphs."""
    from reportlab.pdfbase.ttfonts import TTFont

    windows_fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    candidates = [
        {
            "ARAUnicode": Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
            "ARAUnicode-Bold": Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
            "ARAUnicode-Italic": Path("/System/Library/Fonts/Supplemental/Arial Italic.ttf"),
            "ARAUnicode-BoldItalic": Path("/System/Library/Fonts/Supplemental/Arial Bold Italic.ttf"),
        },
        {
            "ARAUnicode": Path("/Library/Fonts/Arial.ttf"),
            "ARAUnicode-Bold": Path("/Library/Fonts/Arial Bold.ttf"),
            "ARAUnicode-Italic": Path("/Library/Fonts/Arial Italic.ttf"),
            "ARAUnicode-BoldItalic": Path("/Library/Fonts/Arial Bold Italic.ttf"),
        },
        {
            "ARAUnicode": windows_fonts / "arial.ttf",
            "ARAUnicode-Bold": windows_fonts / "arialbd.ttf",
            "ARAUnicode-Italic": windows_fonts / "ariali.ttf",
            "ARAUnicode-BoldItalic": windows_fonts / "arialbi.ttf",
        },
        {
            "ARAUnicode": Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            "ARAUnicode-Bold": Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
            "ARAUnicode-Italic": Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf"),
            "ARAUnicode-BoldItalic": Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf"),
        },
        {
            "ARAUnicode": Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"),
            "ARAUnicode-Bold": Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf"),
            "ARAUnicode-Italic": Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Italic.ttf"),
            "ARAUnicode-BoldItalic": Path("/usr/share/fonts/truetype/liberation2/LiberationSans-BoldItalic.ttf"),
        },
        {
            "ARAUnicode": Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
            "ARAUnicode-Bold": Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
            "ARAUnicode-Italic": Path("/usr/share/fonts/truetype/liberation/LiberationSans-Italic.ttf"),
            "ARAUnicode-BoldItalic": Path("/usr/share/fonts/truetype/liberation/LiberationSans-BoldItalic.ttf"),
        },
    ]
    required_glyphs = tuple(map(ord, "Δβμ≥—“°"))
    for candidate in candidates:
        if not all(path.is_file() for path in candidate.values()):
            continue
        try:
            probe = TTFont("ARAUnicodeProbe", str(candidate["ARAUnicode"]))
            if all(codepoint in probe.face.charToGlyph for codepoint in required_glyphs):
                return candidate
        except Exception:
            continue
    raise RuntimeError(
        "PDF export needs an installed Unicode font with Greek/scientific symbol support. "
        "Install Arial (macOS/Windows), DejaVu Sans, or Liberation Sans."
    )


class ReportGenerator:
    """Render reports without exposing internal evidence identifiers or raw traces."""

    @staticmethod
    def status_label(status: str) -> str:
        """Describe heuristic text checks without implying scientific verification."""
        return {
            "verified": "TEXTUALLY SUPPORTED (HEURISTIC)",
            "conflicting": "POSSIBLE CONFLICT",
            "insufficient": "INSUFFICIENT EVIDENCE",
            "unverified": "NOT ASSESSED",
        }.get((status or "").lower(), (status or "UNKNOWN").upper())

    @staticmethod
    def source_reference_map(report: ResearchReport) -> dict[str, int]:
        """Assign stable, reader-friendly reference numbers in report order."""
        return {evidence.id: index for index, evidence in enumerate(report.evidence_pool, 1)}

    @staticmethod
    def _reference_text(evidence_ids, references: dict[str, int]) -> str:
        numbers = [references[item] for item in evidence_ids if item in references]
        return ", ".join(f"[{number}]" for number in dict.fromkeys(numbers)) or "None"

    @staticmethod
    def _finding_text(finding: str, references: dict[str, int]) -> str:
        text = str(finding or "")
        # Replace longest evidence IDs first so ev_1 cannot corrupt ev_10.
        for evidence_id, number in sorted(references.items(), key=lambda item: len(item[0]), reverse=True):
            text = text.replace(f"[{evidence_id}]", f"[{number}]")
            text = re.sub(
                rf"(?<![A-Za-z0-9_]){re.escape(evidence_id)}(?![A-Za-z0-9_])",
                f"[{number}]",
                text,
            )
        return re.sub(r"\s+", " ", text).strip()

    @staticmethod
    def _source_type_label(source_type: str) -> str:
        return {
            "web": "General website",
            "arxiv": "arXiv preprint",
            "crossref": "Crossref publication record",
            "deep_pdf_chunk": "Full-text PDF passage",
            "local_pdf": "Uploaded PDF",
        }.get((source_type or "").lower(), (source_type or "Source").replace("_", " ").title())

    @staticmethod
    def _safe_url(value: str | None) -> str:
        try:
            parsed = urlsplit(str(value or ""))
            if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
                return ""
            if parsed.username is not None or parsed.password is not None:
                return ""
            return str(value)
        except ValueError:
            return ""

    @staticmethod
    def _is_metadata_only(evidence) -> bool:
        return not is_substantive_evidence(evidence.excerpt, source_title=evidence.source_title)

    @staticmethod
    def to_markdown(report: ResearchReport) -> str:
        """Create a compact report with numbered sources and no implementation IDs."""
        def md(value) -> str:
            return html_lib.escape(str(value if value is not None else ""), quote=False).replace("|", "&#124;").replace("`", "&#96;")

        references = ReportGenerator.source_reference_map(report)
        date_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(report.created_at))
        lines = [
            f"# Research Report: {md(report.query)}", "",
            f"- **Date:** {date_str}",
            f"- **Research mode:** {md(report.mode.value.replace('_', ' ').title())}",
            f"- **Research topic:** {md(report.research_topic or report.query)}",
            f"- **Distinct sources:** {report.total_sources_consulted}",
            f"- **Research status:** {md(report.status.capitalize())}", "",
            "## Executive Summary", "", md(report.executive_summary), "",
            "## Key Findings", "",
        ]
        if report.findings:
            lines.extend(f"{index}. {md(ReportGenerator._finding_text(item, references))}"
                         for index, item in enumerate(report.findings, 1))
        else:
            lines.append("No evidence-backed findings were produced.")
        lines.extend([
            "", "## Claim Assessment", "",
            "These checks assess cited text and source relevance using deterministic heuristics. They do not establish scientific truth, clinical validity or peer review.", "",
            "| Claim | Assessment | Supporting sources |",
            "| :--- | :--- | :--- |",
        ])
        for claim in report.claims:
            lines.append(
                f"| {md(claim.statement)} | **{md(ReportGenerator.status_label(claim.verification_status))}** | "
                f"{md(ReportGenerator._reference_text(claim.evidence_ids, references))} |"
            )
        if not report.claims:
            lines.append("| No claims were assessed. | — | — |")
        lines.extend(["", "## Sources", ""])
        if not report.evidence_pool:
            lines.append("No sources were retrieved.")
        for evidence in report.evidence_pool:
            number = references[evidence.id]
            title = md(evidence.source_title)
            page = f" — page {evidence.page_number}" if evidence.page_number else ""
            lines.append(f"### [{number}] {title}{page}")
            lines.append(f"- **Type:** {md(ReportGenerator._source_type_label(evidence.source_type))}")
            if evidence.publication_type:
                lines.append(f"- **Publication type:** {md(evidence.publication_type)}")
            if evidence.citation:
                lines.append(f"- **Citation:** {md(evidence.citation)}")
            if evidence.doi and re.fullmatch(r"10\.\d{4,9}/\S+", evidence.doi, flags=re.I):
                doi = quote(evidence.doi, safe="/.-_")
                lines.append(f"- **DOI:** [{md(evidence.doi)}](https://doi.org/{doi})")
            safe_url = ReportGenerator._safe_url(evidence.url)
            if safe_url:
                lines.append(f"- **Source link:** [{md(safe_url)}]({quote(safe_url, safe=':/?&=#%._-+~')})")
            if ReportGenerator._is_metadata_only(evidence):
                lines.append("- **Evidence note:** Metadata-only record; not used as substantive claim evidence.")
            else:
                lines.append(f"- **Passage relevance (heuristic):** {int(evidence.relevance_score * 100)}%")
                lines.extend(["", "> " + md(evidence.excerpt.strip()).replace("\n", "\n> ")])
            lines.append("")
        lines.extend([
            "## Method and Limitations", "",
            f"The run used {md(report.mode.value.replace('_', ' '))} research. It recorded {len(report.execution_trace)} internal workflow steps and {report.total_retries} retry attempt(s).",
            "Search-result snippets and bibliographic records are not full-text review. Textual support checks are heuristic and do not replace expert assessment of the original sources.",
        ])
        if report.provider_notices:
            lines.extend(["", "## Source Notices", ""])
            lines.extend(f"- {md(notice)}" for notice in report.provider_notices)
        return "\n".join(lines)

    @staticmethod
    def to_html(report: ResearchReport) -> str:
        """Create accessible responsive HTML with consistent numbered references."""
        def esc(value) -> str:
            return html_lib.escape(str(value if value is not None else ""), quote=True)

        references = ReportGenerator.source_reference_map(report)
        date_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(report.created_at))
        findings_html = "".join(
            f"<li>{esc(ReportGenerator._finding_text(item, references))}</li>"
            for item in report.findings
        ) or "<li>No evidence-backed findings were produced.</li>"
        claims_html = []
        for claim in report.claims:
            status = claim.verification_status.lower()
            status_class = "supported" if status == "verified" else "conflict" if status == "conflicting" else "limited"
            claims_html.append(
                "<tr>"
                f"<td>{esc(claim.statement)}</td>"
                f"<td><span class='status {status_class}'>{esc(ReportGenerator.status_label(status))}</span></td>"
                f"<td>{esc(ReportGenerator._reference_text(claim.evidence_ids, references))}</td>"
                "</tr>"
            )
        if not claims_html:
            claims_html.append("<tr><td colspan='3'>No claims were assessed.</td></tr>")
        source_cards = []
        for evidence in report.evidence_pool:
            number = references[evidence.id]
            page = f" · Page {int(evidence.page_number)}" if evidence.page_number else ""
            url = ReportGenerator._safe_url(evidence.url)
            links = []
            if evidence.doi and re.fullmatch(r"10\.\d{4,9}/\S+", evidence.doi, flags=re.I):
                doi_url = "https://doi.org/" + quote(evidence.doi, safe="/.-_")
                links.append(f"<a href='{esc(doi_url)}' target='_blank' rel='noopener noreferrer'>DOI</a>")
            if url:
                links.append(f"<a href='{esc(url)}' target='_blank' rel='noopener noreferrer'>Open source</a>")
            if ReportGenerator._is_metadata_only(evidence):
                detail = "<p class='note'>Metadata-only record. This source was not used as substantive claim evidence.</p>"
            else:
                detail = f"<blockquote>{esc(evidence.excerpt.strip())}</blockquote>"
            source_cards.append(
                f"<article class='source-card' id='source-{number}'>"
                f"<h3>[{number}] {esc(evidence.source_title)}{esc(page)}</h3>"
                f"<p class='meta'>{esc(ReportGenerator._source_type_label(evidence.source_type))}"
                f"{(' · ' + esc(evidence.publication_type)) if evidence.publication_type else ''}"
                f"{(' · ' + esc(evidence.citation)) if evidence.citation else ''}</p>"
                f"<p class='links'>{' · '.join(links)}</p>{detail}</article>"
            )
        if not source_cards:
            source_cards.append("<p class='note'>No sources were retrieved.</p>")
        notices_html = (
            "<h2>Source Notices</h2><ul>"
            + "".join(f"<li>{esc(notice)}</li>" for notice in report.provider_notices)
            + "</ul>"
            if report.provider_notices else ""
        )
        return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Research Report — {esc(report.query)}</title>
<style>
:root{{--ink:#172033;--muted:#64748b;--line:#e2e8f0;--primary:#24448f;--paper:#fff;--wash:#f6f8fc}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--wash);color:var(--ink);font:15px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}}
main{{max-width:940px;margin:32px auto;padding:40px;background:var(--paper);border:1px solid var(--line);border-radius:14px}}
h1{{font-size:30px;line-height:1.25;color:var(--primary);margin:0 0 16px}}h2{{font-size:21px;margin:32px 0 12px;padding-bottom:7px;border-bottom:1px solid var(--line);break-after:avoid}}
.meta{{color:var(--muted);font-size:13px}}.summary{{padding:18px 20px;background:#eff5ff;border-left:4px solid var(--primary);border-radius:0 9px 9px 0}}
li{{margin:10px 0}}table{{width:100%;border-collapse:collapse;margin:12px 0 24px}}th,td{{padding:12px;text-align:left;vertical-align:top;border:1px solid var(--line)}}th{{background:#f8fafc}}tr{{break-inside:avoid}}
.status{{font-size:11px;font-weight:700;padding:4px 7px;border-radius:5px}}.supported{{background:#e8f7ed;color:#17633a}}.conflict{{background:#ffeded;color:#9c2424}}.limited{{background:#fff5dd;color:#855410}}
.source-card{{border:1px solid var(--line);border-radius:9px;padding:16px;margin:12px 0;break-inside:avoid}}.source-card h3{{font-size:16px;margin:0 0 4px}}.source-card .meta{{margin:4px 0 8px}}.links a{{color:var(--primary)}}blockquote{{margin:10px 0 0;padding:12px 15px;background:#f8fafc;border-left:3px solid #cbd5e1;font-style:normal}}.note{{font-size:13px;color:var(--muted)}}
@media(max-width:680px){{main{{margin:0;padding:22px;border:0;border-radius:0}}h1{{font-size:24px}}table{{display:block;overflow-x:auto}}}}
@media print{{body{{background:white}}main{{max-width:none;margin:0;padding:0;border:0}}.source-card,tr{{break-inside:avoid}}a{{color:inherit;text-decoration:none}}}}
</style></head><body><main>
<h1>Research Report: {esc(report.query)}</h1>
<p class="meta">{esc(date_str)} · {esc(report.mode.value.replace('_',' ').title())} · Research topic: {esc(report.research_topic or report.query)} · {report.total_sources_consulted} distinct sources · {report.total_retries} retries</p>
<h2>Executive Summary</h2><div class="summary">{esc(report.executive_summary)}</div>
<h2>Key Findings</h2><ol>{findings_html}</ol>
<h2>Claim Assessment</h2><p class="meta">These checks assess cited text using deterministic heuristics. They are not scientific validation or peer review.</p>
<table><thead><tr><th>Claim</th><th>Assessment</th><th>Supporting sources</th></tr></thead><tbody>{''.join(claims_html)}</tbody></table>
<h2>Sources</h2>{''.join(source_cards)}
{notices_html}
<h2>Method and Limitations</h2><p>The run used {esc(report.mode.value.replace('_',' '))} research and recorded {len(report.execution_trace)} internal workflow steps. Search snippets and bibliographic metadata are not substitutes for reviewing full source documents. Text matching does not prove scientific truth.</p>
</main></body></html>"""

    @staticmethod
    def to_pdf(report: ResearchReport, output_path: str) -> str:
        """Create a paginated PDF with source cards kept together across pages."""
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import letter
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

        # Verify symbol coverage before generating so scientific characters are
        # never silently replaced by missing-glyph boxes in the exported PDF.
        font_files = _resolve_pdf_font_files()
        for font_name, font_path in font_files.items():
            try:
                pdfmetrics.getFont(font_name)
            except KeyError:
                pdfmetrics.registerFont(TTFont(font_name, str(font_path)))
        pdfmetrics.registerFontFamily(
            "ARAUnicode",
            normal="ARAUnicode",
            bold="ARAUnicode-Bold",
            italic="ARAUnicode-Italic",
            boldItalic="ARAUnicode-BoldItalic",
        )

        def pdf_text(value) -> str:
            return xml_escape(str(value if value is not None else "")).replace("\n", "<br/>")

        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        doc = SimpleDocTemplate(output_path, pagesize=letter, rightMargin=42, leftMargin=42, topMargin=48, bottomMargin=48)
        styles = getSampleStyleSheet()
        title = ParagraphStyle("ReportTitle", parent=styles["Title"], fontName="ARAUnicode-Bold",
                               fontSize=19, leading=24, alignment=0,
                               textColor=colors.HexColor("#24448f"), spaceAfter=12)
        heading = ParagraphStyle("ReportHeading", parent=styles["Heading2"], fontName="ARAUnicode-Bold",
                                 fontSize=13, leading=17, textColor=colors.HexColor("#172033"),
                                 spaceBefore=15, spaceAfter=7, keepWithNext=True)
        body = ParagraphStyle("ReportBody", parent=styles["BodyText"], fontName="ARAUnicode",
                               fontSize=9.5, leading=13, spaceAfter=5)
        meta = ParagraphStyle("ReportMeta", parent=body, fontSize=8.5, textColor=colors.HexColor("#64748b"))
        section_intro = ParagraphStyle("ReportSectionIntro", parent=meta, keepWithNext=True)
        quote_style = ParagraphStyle("ReportQuote", parent=body, leftIndent=12, rightIndent=8,
                               backColor=colors.HexColor("#f8fafc"), borderColor=colors.HexColor("#cbd5e1"),
                               borderWidth=0, borderPadding=7)
        references = ReportGenerator.source_reference_map(report)
        date_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(report.created_at))
        story = [
            Paragraph(f"Research Report: {pdf_text(report.query)}", title),
            Paragraph(f"{pdf_text(date_str)} · {pdf_text(report.mode.value.replace('_',' ').title())} · "
                      f"Research topic: {pdf_text(report.research_topic or report.query)} · "
                      f"{report.total_sources_consulted} distinct sources · {report.total_retries} retries", meta),
            KeepTogether([
                Paragraph("Executive Summary", heading),
                Paragraph(pdf_text(report.executive_summary), body),
            ]),
            Paragraph("Key Findings", heading),
        ]
        if report.findings:
            for index, finding in enumerate(report.findings, 1):
                story.append(Paragraph(f"<b>{index}.</b> {pdf_text(ReportGenerator._finding_text(finding, references))}", body))
        else:
            story.append(Paragraph("No evidence-backed findings were produced.", body))
        story.extend([
            Paragraph("Claim Assessment", heading),
            Paragraph("These checks assess cited text using deterministic heuristics. They are not scientific validation or peer review.", section_intro),
        ])
        table_data = [["Claim", "Assessment", "Sources"]]
        for claim in report.claims:
            table_data.append([
                Paragraph(pdf_text(claim.statement), body),
                Paragraph(pdf_text(ReportGenerator.status_label(claim.verification_status)), body),
                Paragraph(pdf_text(ReportGenerator._reference_text(claim.evidence_ids, references)), body),
            ])
        if len(table_data) > 1:
            table_styles = [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef2f8")),
                ("FONTNAME", (0, 0), (-1, 0), "ARAUnicode-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#dbe2ec")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
            # Prevent individual claim rows from splitting across page boundaries.
            for row_idx in range(len(table_data)):
                table_styles.append(("NOSPLIT", (0, row_idx), (-1, row_idx)))
            table = Table(table_data, colWidths=[285, 128, 100], repeatRows=1, splitByRow=1, hAlign="LEFT")
            table.setStyle(TableStyle(table_styles))
            story.append(table)
        else:
            story.append(Paragraph("No claims were assessed.", body))
        story.append(Paragraph("Sources", heading))
        if not report.evidence_pool:
            story.append(Paragraph("No sources were retrieved.", body))
        for evidence in report.evidence_pool:
            number = references[evidence.id]
            page = f" · Page {int(evidence.page_number)}" if evidence.page_number else ""
            block = [Paragraph(f"<b>[{number}] {pdf_text(evidence.source_title)}{pdf_text(page)}</b>", body)]
            source_meta = [ReportGenerator._source_type_label(evidence.source_type)]
            if evidence.publication_type:
                source_meta.append(evidence.publication_type)
            if evidence.citation:
                source_meta.append(evidence.citation)
            block.append(Paragraph(pdf_text(" · ".join(source_meta)), meta))
            safe_url = ReportGenerator._safe_url(evidence.url)
            if safe_url:
                block.append(Paragraph(f'<link href="{pdf_text(safe_url)}" color="#24448f">Open source</link>', meta))
            if evidence.doi and re.fullmatch(r"10\.\d{4,9}/\S+", evidence.doi, flags=re.I):
                doi_url = "https://doi.org/" + quote(evidence.doi, safe="/.-_")
                block.append(Paragraph(f'<link href="{pdf_text(doi_url)}" color="#24448f">DOI: {pdf_text(evidence.doi)}</link>', meta))
            if ReportGenerator._is_metadata_only(evidence):
                block.append(Paragraph("Metadata-only record; not used as substantive claim evidence.", meta))
            else:
                excerpt_text = evidence.excerpt.strip()
                if len(excerpt_text) > 950:
                    excerpt_text = excerpt_text[:947].rsplit(" ", 1)[0] + "..."
                block.append(Paragraph(pdf_text(excerpt_text), quote_style))
            block.append(Spacer(1, 7))
            story.append(KeepTogether(block))
        if report.provider_notices:
            notice_block = [Paragraph("Source Notices", heading)]
            for notice in report.provider_notices:
                notice_block.append(Paragraph(f"• {pdf_text(notice)}", body))
            story.append(KeepTogether(notice_block))
        story.append(KeepTogether([
            Paragraph("Method and Limitations", heading),
            Paragraph(
                f"The run used {pdf_text(report.mode.value.replace('_',' '))} research. "
                "Search-result snippets and bibliographic records are not full-text review. "
                "Textual support checks are heuristic and do not establish scientific truth or peer review.", body
            ),
        ]))
        doc.build(story)
        return output_path
