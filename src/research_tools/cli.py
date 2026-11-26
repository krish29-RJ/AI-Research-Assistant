import argparse
import json
import os
from pathlib import Path

from .client import ResearchClient


def main(argv=None):
    parser = argparse.ArgumentParser(description="Ripunjay's research and PDF tools")
    parser.add_argument("--email", default=os.getenv("CROSSREF_EMAIL"), help="Optional contact email for API identification")
    parser.add_argument("--output", type=Path, help="Save JSON to a file instead of stdout")
    commands = parser.add_subparsers(dest="command", required=True)
    search = commands.add_parser("search", help="Search arXiv and/or Crossref")
    search.add_argument("query")
    search.add_argument("--source", choices=("all", "arxiv", "crossref"), default="all")
    search.add_argument("--limit", type=int, default=5, help="Results per provider (1-100)")
    doi = commands.add_parser("doi", help="Retrieve a Crossref DOI record")
    doi.add_argument("doi")
    extract = commands.add_parser("extract", help="Extract a local PDF; no network or AI required")
    extract.add_argument("path")
    extract.add_argument("--paper-id")
    download = commands.add_parser("download", help="Download an accessible public PDF URL")
    download.add_argument("url")
    download.add_argument("--directory", default="data/pdfs")
    args = parser.parse_args(argv)
    with ResearchClient(email=args.email, download_dir=getattr(args, "directory", "data/pdfs")) as client:
        if args.command == "search":
            result = client.search(args.query, sources=("arxiv", "crossref") if args.source == "all" else (args.source,), limit=args.limit)
        elif args.command == "doi":
            result = client.lookup_doi(args.doi)
        elif args.command == "extract":
            result = client.extract_pdf(args.path, paper_id=args.paper_id)
        else:
            result = client.download_pdf(url=args.url)
    payload = json.dumps(result.to_dict(), ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload, encoding="utf-8")
    else:
        print(payload, end="")
    return 1 if result.status == "error" else 0
