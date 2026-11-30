"""
Research Report Generator.
Corresponds to UI & Report Generation stage (Pranav Singh).

Compiles structured ResearchReport objects into exportable formats:
- Markdown (.md)
- Clean, print-ready HTML (.html)
- Standard PDF (.pdf) using ReportLab
"""

import os
import time
from typing import Optional
from core.schemas import ResearchReport


class ReportGenerator:
    """
    Renders research reports into Markdown, HTML, and PDF formats.
    """

    @staticmethod
    def to_markdown(report: ResearchReport) -> str:
        """Export research report to standard Markdown format."""
        date_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(report.created_at))
        lines = [
            f"# Research Report: {report.query}",
            "",
            f"- **Date**: {date_str}",
            f"- **Mode**: {report.mode.value}",
            f"- **Status**: {report.status.capitalize()}",
            f"- **Sources Evaluated**: {report.total_sources_consulted}",
            f"- **Autonomous Retries**: {report.total_retries}",
            "",
            "## Executive Summary",
            "",
            report.executive_summary,
            "",
            "## Key Findings",
            ""
        ]

        for idx, finding in enumerate(report.findings, 1):
            lines.append(f"{idx}. {finding}")
        lines.append("")

        lines.extend([
            "## Verified Claims",
            "",
            "| Claim ID | Statement | Status | Confidence | References |",
            "| :--- | :--- | :--- | :--- | :--- |"
        ])

        for claim in report.claims:
            refs = ", ".join(claim.evidence_ids) if claim.evidence_ids else "None"
            statement = claim.statement.replace("|", "\\|")
            lines.append(
                f"| `{claim.claim_id}` | {statement} | **{claim.verification_status.upper()}** | {int(claim.confidence * 100)}% | {refs} |"
            )
        lines.append("")

        lines.extend([
            "## Evidence Pool",
            ""
        ])

        for ev in report.evidence_pool:
            loc = f" (Page {ev.page_number})" if ev.page_number else ""
            lines.append(f"### [{ev.id}] {ev.source_title}{loc}")
            lines.append(f"- **Type**: {ev.source_type}")
            lines.append(f"- **Citation**: {ev.citation}")
            if ev.doi:
                lines.append(f"- **DOI**: [{ev.doi}](https://doi.org/{ev.doi})")
            if ev.url:
                lines.append(f"- **URL**: [{ev.url}]({ev.url})")
            lines.append(f"- **Excerpt**:")
            lines.append(f"> {ev.excerpt.strip()}")
            lines.append("")

        lines.extend([
            "## Execution Trace",
            "",
            f"Total execution steps recorded: {len(report.execution_trace)}."
        ])
        for step in report.execution_trace:
            lines.append(f"- **Step {step.step_number}** ({step.action}): `{step.details}`")

        return "\n".join(lines)

    @staticmethod
    def to_html(report: ResearchReport) -> str:
        """Export research report to clean, responsive HTML with print-ready styling."""
        date_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(report.created_at))

        def badge_class(status: str) -> str:
            st = status.lower()
            if st == "verified":
                return "badge-verified"
            if st == "conflicting":
                return "badge-conflicting"
            return "badge-insufficient"

        findings_html = "".join(f"<li>{f}</li>" for f in report.findings)

        claims_rows = []
        for c in report.claims:
            badge = f'<span class="badge {badge_class(c.verification_status)}">{c.verification_status.upper()}</span>'
            refs = ", ".join(f"<code>{eid}</code>" for eid in c.evidence_ids) or "None"
            conf = f"{int(c.confidence * 100)}%"
            claims_rows.append(f"""
            <tr>
                <td><code>{c.claim_id}</code></td>
                <td>{c.statement}</td>
                <td>{badge}</td>
                <td>{conf}</td>
                <td>{refs}</td>
            </tr>
            """)
        claims_table_html = "".join(claims_rows)

        evidence_cards = []
        for ev in report.evidence_pool:
            page_info = f'<span class="page-tag">Page {ev.page_number}</span>' if ev.page_number else ""
            doi_link = f'<a href="https://doi.org/{ev.doi}" target="_blank">DOI: {ev.doi}</a>' if ev.doi else ""
            url_link = f'<a href="{ev.url}" target="_blank">Source Link</a>' if ev.url else ""
            meta_links = " | ".join(filter(None, [doi_link, url_link]))

            evidence_cards.append(f"""
            <div class="evidence-card">
                <div class="evidence-header">
                    <span class="evidence-id">[{ev.id}]</span>
                    <strong>{ev.source_title}</strong> {page_info}
                </div>
                <div class="evidence-meta">
                    <span>Source: {ev.source_type}</span>
                    <span>Citation: {ev.citation}</span>
                    {f'<span>{meta_links}</span>' if meta_links else ''}
                </div>
                <div class="evidence-excerpt">
                    "{ev.excerpt.strip()}"
                </div>
            </div>
            """)
        evidence_html = "".join(evidence_cards)

        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Research Report - {report.query}</title>
<style>
    :root {{
        --primary: #1e3a8a;
        --text: #1f2937;
        --bg: #f9fafb;
        --card-bg: #ffffff;
        --border: #e5e7eb;
    }}
    body {{
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
        line-height: 1.6;
        color: var(--text);
        background: var(--bg);
        margin: 0;
        padding: 2rem;
    }}
    .container {{
        max-width: 900px;
        margin: 0 auto;
        background: var(--card-bg);
        padding: 2.5rem;
        border-radius: 8px;
        box-shadow: 0 1px 3px rgba(0,0,0,0.1);
    }}
    h1 {{ color: var(--primary); margin-top: 0; font-size: 1.8rem; }}
    h2 {{ color: #111827; border-bottom: 2px solid #f3f4f6; padding-bottom: 0.4rem; margin-top: 2rem; }}
    .meta-bar {{
        display: flex;
        flex-wrap: wrap;
        gap: 1rem;
        background: #f3f4f6;
        padding: 0.75rem 1rem;
        border-radius: 6px;
        font-size: 0.88rem;
        margin-bottom: 1.5rem;
    }}
    .summary-box {{
        background: #eff6ff;
        border-left: 4px solid var(--primary);
        padding: 1rem 1.25rem;
        border-radius: 0 4px 4px 0;
        margin-bottom: 1.5rem;
    }}
    table {{
        width: 100%;
        border-collapse: collapse;
        margin-top: 1rem;
        font-size: 0.9rem;
    }}
    th, td {{
        border: 1px solid var(--border);
        padding: 0.65rem 0.75rem;
        text-align: left;
    }}
    th {{ background: #f9fafb; }}
    .badge {{
        display: inline-block;
        padding: 0.2rem 0.5rem;
        border-radius: 4px;
        font-size: 0.75rem;
        font-weight: 600;
        letter-spacing: 0.5px;
    }}
    .badge-verified {{ background: #dcfce7; color: #15803d; }}
    .badge-conflicting {{ background: #fee2e2; color: #b91c1c; }}
    .badge-insufficient {{ background: #fef3c7; color: #b45309; }}
    .evidence-card {{
        border: 1px solid var(--border);
        border-radius: 6px;
        padding: 1rem;
        margin-bottom: 1rem;
        background: #fafafa;
    }}
    .evidence-header {{ font-size: 0.95rem; margin-bottom: 0.35rem; }}
    .evidence-id {{ font-weight: bold; color: var(--primary); margin-right: 0.5rem; }}
    .page-tag {{ background: #e0e7ff; color: #3730a3; padding: 0.15rem 0.4rem; border-radius: 4px; font-size: 0.78rem; font-weight: 600; }}
    .evidence-meta {{ font-size: 0.8rem; color: #6b7280; display: flex; flex-wrap: wrap; gap: 0.75rem; margin-bottom: 0.5rem; }}
    .evidence-excerpt {{ font-size: 0.88rem; font-style: italic; background: #ffffff; padding: 0.75rem; border-radius: 4px; border-left: 3px solid #cbd5e1; }}
    @media print {{
        body {{ background: white; padding: 0; }}
        .container {{ box-shadow: none; padding: 0; max-width: 100%; }}
        h1 {{ font-size: 1.5rem; }}
    }}
</style>
</head>
<body>
<div class="container">
    <h1>Research Report: {report.query}</h1>
    <div class="meta-bar">
        <span><strong>Date:</strong> {date_str}</span>
        <span><strong>Mode:</strong> {report.mode.value}</span>
        <span><strong>Sources Consulted:</strong> {report.total_sources_consulted}</span>
        <span><strong>Retries:</strong> {report.total_retries}</span>
    </div>

    <h2>Executive Summary</h2>
    <div class="summary-box">
        {report.executive_summary}
    </div>

    <h2>Key Findings</h2>
    <ol>
        {findings_html}
    </ol>

    <h2>Verified Claims</h2>
    <table>
        <thead>
            <tr>
                <th>ID</th>
                <th>Assertion / Claim</th>
                <th>Status</th>
                <th>Confidence</th>
                <th>Evidence Reference</th>
            </tr>
        </thead>
        <tbody>
            {claims_table_html}
        </tbody>
    </table>

    <h2>Evidence Pool</h2>
    {evidence_html}
</div>
</body>
</html>"""
        return html

    @staticmethod
    def to_pdf(report: ResearchReport, output_path: str) -> str:
        """Export research report to standard PDF file using ReportLab."""
        from reportlab.lib.pagesizes import letter
        from reportlab.lib import colors
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

        doc = SimpleDocTemplate(
            output_path,
            pagesize=letter,
            rightMargin=40,
            leftMargin=40,
            topMargin=40,
            bottomMargin=40
        )

        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            'DocTitle',
            parent=styles['Heading1'],
            fontSize=18,
            leading=22,
            textColor=colors.HexColor('#1e3a8a'),
            spaceAfter=10
        )
        heading_style = ParagraphStyle(
            'SectionHeading',
            parent=styles['Heading2'],
            fontSize=14,
            leading=18,
            textColor=colors.HexColor('#111827'),
            spaceBefore=14,
            spaceAfter=6
        )
        body_style = ParagraphStyle(
            'Body',
            parent=styles['Normal'],
            fontSize=10,
            leading=14,
            textColor=colors.HexColor('#1f2937')
        )
        quote_style = ParagraphStyle(
            'Quote',
            parent=body_style,
            fontName='Helvetica-Oblique',
            leftIndent=15,
            rightIndent=15,
            textColor=colors.HexColor('#4b5563')
        )

        story = []

        # Title and metadata
        story.append(Paragraph(f"Research Report: {report.query}", title_style))
        date_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(report.created_at))
        meta_text = (
            f"<b>Date:</b> {date_str} | <b>Mode:</b> {report.mode.value} | "
            f"<b>Sources:</b> {report.total_sources_consulted} | <b>Retries:</b> {report.total_retries}"
        )
        story.append(Paragraph(meta_text, body_style))
        story.append(Spacer(1, 12))

        # Executive Summary
        story.append(Paragraph("Executive Summary", heading_style))
        story.append(Paragraph(report.executive_summary, body_style))
        story.append(Spacer(1, 10))

        # Key Findings
        story.append(Paragraph("Key Findings", heading_style))
        for idx, finding in enumerate(report.findings, 1):
            story.append(Paragraph(f"<b>{idx}.</b> {finding}", body_style))
            story.append(Spacer(1, 4))
        story.append(Spacer(1, 8))

        # Verified Claims Table
        story.append(Paragraph("Verified Claims", heading_style))
        table_data = [["ID", "Claim Statement", "Status", "Confidence"]]
        for c in report.claims:
            table_data.append([
                c.claim_id,
                Paragraph(c.statement, body_style),
                c.verification_status.upper(),
                f"{int(c.confidence * 100)}%"
            ])

        claims_table = Table(table_data, colWidths=[55, 330, 85, 60])
        claims_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#f3f4f6')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.HexColor('#111827')),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
            ('TOPPADDING', (0, 0), (-1, -1), 6),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#e5e7eb')),
            ('VALIGN', (0, 0), (-1, -1), 'TOP')
        ]))
        story.append(claims_table)
        story.append(Spacer(1, 14))

        # Evidence Passages
        story.append(Paragraph("Evidence Pool", heading_style))
        for ev in report.evidence_pool[:8]:
            page_str = f", Page {ev.page_number}" if ev.page_number else ""
            ev_title = f"<b>[{ev.id}]</b> {ev.source_title}{page_str} (<i>{ev.source_type}</i>)"
            story.append(Paragraph(ev_title, body_style))
            story.append(Paragraph(f'"{ev.excerpt.strip()}"', quote_style))
            story.append(Spacer(1, 6))

        doc.build(story)
        return output_path
