"""
AI Research Assistant - Main Entrypoint
Second Stage: Agent Logic & Backend (Shivansh Goel)

Supports:
- CLI mode for online research, offline Mac PDF analysis, and hybrid research
- Server mode for Flutter desktop/mobile GUI connection (FastAPI)
"""

import argparse
import json
import sys
import uvicorn
from core.schemas import ResearchMode
from core.agent import AutonomousResearchAgent
from core.report_generator import ReportGenerator
from api.server import app


def run_cli(args):
    agent = AutonomousResearchAgent()
    print(f"\n==========================================")
    print(f" AI Research Assistant - Autonomous Agent")
    print(f" Mode: {args.mode.upper()}")
    print(f" Query: {args.query}")
    print(f"==========================================\n")

    report = agent.run(
        query=args.query,
        mode=ResearchMode(args.mode),
        local_pdf_path=args.pdf,
        auto_extract_top_pdf=not args.no_deep_extract
    )

    print(f"--- Executive Summary ---")
    print(report.executive_summary)
    print(f"\n--- Findings ({len(report.findings)}) ---")
    for idx, f in enumerate(report.findings, 1):
        print(f"  {idx}. {f}")

    print(f"\n--- Claim Evidence Checks ({len(report.claims)}) ---")
    print("These are heuristic citation/text checks, not proof of scientific truth or source reliability.")
    for c in report.claims:
        print(f"  [{c.claim_id}] [{ReportGenerator.status_label(c.verification_status)}] (Confidence: {int(c.confidence * 100)}%): {c.statement}")
        print(f"    Evidence IDs: {', '.join(c.evidence_ids)}")

    print(f"\n--- Evidence Pool ({len(report.evidence_pool)}) ---")
    for ev in report.evidence_pool[:5]:
        loc = f" (Page {ev.page_number})" if ev.page_number else ""
        print(f"  * [{ev.id}] {ev.source_title}{loc}")
        print(f"    Citation: {ev.citation}")
        print(f"    Excerpt: {ev.excerpt[:120]}...\n")

    print(f"Total Sources: {report.total_sources_consulted} | Retries: {report.total_retries}")
    
    if args.output:
        with open(args.output, "w") as f:
            json.dump(report.model_dump(), f, indent=2)
        print(f"\n[Saved JSON report to {args.output}]")

    if args.export_md:
        with open(args.export_md, "w") as f:
            f.write(ReportGenerator.to_markdown(report))
        print(f"[Exported Markdown report to {args.export_md}]")

    if args.export_html:
        with open(args.export_html, "w") as f:
            f.write(ReportGenerator.to_html(report))
        print(f"[Exported HTML report to {args.export_html}]")

    if args.export_pdf:
        ReportGenerator.to_pdf(report, args.export_pdf)
        print(f"[Exported PDF report to {args.export_pdf}]")


def main():
    parser = argparse.ArgumentParser(description="AI Research Assistant - Autonomous Academic Agent")
    parser.add_argument("--query", "-q", type=str, help="Research query or topic")
    parser.add_argument("--mode", "-m", choices=["online", "offline_mac", "hybrid"], default="online")
    parser.add_argument("--pdf", type=str, help="Path to local PDF for offline analysis")
    parser.add_argument("--no-deep-extract", action="store_true", help="Skip deep full-text PDF download and extraction")
    parser.add_argument("--output", "-o", type=str, help="Output JSON report path")
    parser.add_argument("--export-md", type=str, help="Export formatted Markdown report path")
    parser.add_argument("--export-html", type=str, help="Export formatted HTML report path")
    parser.add_argument("--export-pdf", type=str, help="Export formatted PDF report path")
    parser.add_argument("--serve", action="store_true", help="Start FastAPI server and desktop web UI")
    parser.add_argument("--port", type=int, default=8000, help="Server port (default: 8000)")
    parser.add_argument("--host", type=str, default="127.0.0.1", help="Server host (default: 127.0.0.1)")

    args = parser.parse_args()

    if args.serve:
        print(f"Starting API Server on http://{args.host}:{args.port}...")
        uvicorn.run(app, host=args.host, port=args.port)
    elif args.query:
        run_cli(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
