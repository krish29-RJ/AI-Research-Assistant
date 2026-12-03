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
from core.app_settings import ApplicationSettings, ApplicationSettingsStore
from core.runtime.paths import get_data_dir
from core.searxng_runtime.manager import SearXNGError, SearXNGRuntimeManager
from core.device_assessment.service import apply_runtime_policy
from research_tools.client import ResearchClient
from api.server import app


def _configure_cli_web_search(agent, runtime, settings_store, mode):
    """Apply saved web-search preferences and start only an installed local service."""
    try:
        preferences = settings_store.load()
    except ValueError as exc:
        # A corrupt preferences file must not silently enable a network-backed
        # provider. Leave the file untouched and fail closed for this CLI run.
        preferences = ApplicationSettings(searxng_enabled=False)
        print(f"[Warning] Local settings could not be loaded; web search is disabled for this run: {exc}")

    agent.client.web_search_enabled = preferences.searxng_enabled
    if mode != ResearchMode.ONLINE or not preferences.searxng_enabled:
        if mode == ResearchMode.ONLINE and not preferences.searxng_enabled:
            print("[Info] Local SearXNG is disabled in application settings.")
        return

    try:
        status = runtime.status()
        if not status.get("api_online") and not status.get("installed"):
            agent.client.web_search_enabled = False
            print("[Warning] Local SearXNG is not installed; continuing with academic research providers.")
            return
        result = runtime.start()
        action = result.get("action")
        if action == "started_by_this_app":
            print("[Info] Started the installed local SearXNG service for this CLI run.")
        elif action == "reused_existing_service":
            print("[Info] Reusing the already-running local SearXNG service.")
    except SearXNGError as exc:
        agent.client.web_search_enabled = False
        print(f"[Warning] Local SearXNG could not start; continuing with academic research providers: {exc}")


def _confirm_hybrid_external_search(args) -> bool:
    """Require per-run approval before Hybrid search terms reach providers."""
    if getattr(args, "approve_hybrid_external_search", False) is True:
        return True

    print(
        "Hybrid Mode keeps the PDF file and full text local, but sends search "
        "terms from your question and, when needed, a short topic extracted from "
        "the document to external academic providers (arXiv and Crossref)."
    )
    if not sys.stdin.isatty():
        print(
            "Hybrid research cancelled: rerun interactively and approve, or pass "
            "--approve-hybrid-external-search after reviewing this disclosure."
        )
        return False

    try:
        response = input("Allow this external academic search for this run? [y/N]: ")
    except EOFError:
        return False
    return response.strip().casefold() in {"y", "yes"}


def run_cli(args):
    mode = ResearchMode(args.mode)
    hybrid_external_search_approved = False
    if mode == ResearchMode.HYBRID:
        hybrid_external_search_approved = _confirm_hybrid_external_search(args)
        if not hybrid_external_search_approved:
            raise SystemExit("Hybrid research cancelled; no external academic search was started.")

    runtime = SearXNGRuntimeManager()
    settings_store = ApplicationSettingsStore(get_data_dir() / "app_settings.json")
    agent = AutonomousResearchAgent(
        research_client=ResearchClient(searxng_base_url=runtime.base_url)
    )

    try:
        try:
            applied = apply_runtime_policy(
                ollama_clients=(agent.llm,),
                searxng_runtime=runtime,
            )
            print(
                "[Info] Applied hardware runtime limits: "
                f"profile={applied['compatibility']['profile']}, "
                f"context={applied['policy']['ollama_context_tokens']} tokens, "
                f"SearXNG workers={applied['policy']['suggested_searxng_threads']}."
            )
        except Exception as exc:
            agent.llm.num_ctx = 2048
            runtime.configure_worker_threads(1)
            print(
                "[Warning] Hardware assessment failed; using conservative runtime limits: "
                f"{exc}"
            )
        _configure_cli_web_search(agent, runtime, settings_store, mode)
        print(f"\n==========================================")
        print(f" AI Research Assistant - Autonomous Agent")
        print(f" Mode: {args.mode.upper()}")
        print(f" Query: {args.query}")
        print(f"==========================================\n")

        report = agent.run(
            query=args.query,
            mode=mode,
            local_pdf_path=args.pdf,
            auto_extract_top_pdf=not args.no_deep_extract,
            hybrid_external_search_approved=hybrid_external_search_approved,
        )

        print(f"--- Executive Summary ---")
        print(report.executive_summary)
        print(f"\n--- Findings ({len(report.findings)}) ---")
        for idx, finding in enumerate(report.findings, 1):
            print(f"  {idx}. {finding}")

        print(f"\n--- Claim Evidence Checks ({len(report.claims)}) ---")
        print("These are heuristic citation/text checks, not proof of scientific truth or source reliability.")
        for claim in report.claims:
            print(f"  [{claim.claim_id}] [{ReportGenerator.status_label(claim.verification_status)}] (Confidence: {int(claim.confidence * 100)}%): {claim.statement}")
            print(f"    Evidence IDs: {', '.join(claim.evidence_ids)}")

        print(f"\n--- Evidence Pool ({len(report.evidence_pool)}) ---")
        for evidence in report.evidence_pool[:5]:
            location = f" (Page {evidence.page_number})" if evidence.page_number else ""
            print(f"  * [{evidence.id}] {evidence.source_title}{location}")
            print(f"    Citation: {evidence.citation}")
            print(f"    Excerpt: {evidence.excerpt[:120]}...\n")

        print(f"Total Sources: {report.total_sources_consulted} | Retries: {report.total_retries}")

        if args.output:
            with open(args.output, "w", encoding="utf-8") as output:
                json.dump(report.model_dump(), output, indent=2)
            print(f"\n[Saved JSON report to {args.output}]")

        if args.export_md:
            with open(args.export_md, "w", encoding="utf-8") as output:
                output.write(ReportGenerator.to_markdown(report))
            print(f"[Exported Markdown report to {args.export_md}]")

        if args.export_html:
            with open(args.export_html, "w", encoding="utf-8") as output:
                output.write(ReportGenerator.to_html(report))
            print(f"[Exported HTML report to {args.export_html}]")

        if args.export_pdf:
            ReportGenerator.to_pdf(report, args.export_pdf)
            print(f"[Exported PDF report to {args.export_pdf}]")

    finally:
        try:
            # The manager stops only the child process it started. If start()
            # reused an independently running service, shutdown leaves it alone.
            runtime.shutdown()
        except SearXNGError as exc:
            print(f"[Warning] Could not clean up the CLI-managed SearXNG process: {exc}")


def main():
    parser = argparse.ArgumentParser(description="AI Research Assistant - Autonomous Academic Agent")
    parser.add_argument("--query", "-q", type=str, help="Research query or topic")
    parser.add_argument("--mode", "-m", choices=["online", "offline_mac", "hybrid"], default="online")
    parser.add_argument(
        "--approve-hybrid-external-search",
        action="store_true",
        help="Approve sending question terms and, when needed, a short PDF-derived topic to arXiv and Crossref for this Hybrid run",
    )
    parser.add_argument("--pdf", type=str, help="Path to local PDF for offline analysis")
    parser.add_argument("--no-deep-extract", action="store_true", help="Skip deep full-text PDF download and extraction")
    parser.add_argument("--output", "-o", type=str, help="Output JSON report path")
    parser.add_argument("--export-md", type=str, help="Export formatted Markdown report path")
    parser.add_argument("--export-html", type=str, help="Export formatted HTML report path")
    parser.add_argument("--export-pdf", type=str, help="Export formatted PDF report path")
    parser.add_argument("--serve", action="store_true", help="Start the local API server with the optional legacy browser UI")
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
