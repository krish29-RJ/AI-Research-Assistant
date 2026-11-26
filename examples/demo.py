"""Reproducible offline handover demo; add --live to exercise the actual APIs."""
import argparse
import json
from pathlib import Path
import sys

from reportlab.pdfgen import canvas

from research_tools import ResearchClient, ToolResult
from research_tools.client import deduplicate
from research_tools.providers import parse_arxiv, parse_crossref_item

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "examples" / "outputs"


def save(name, result):
    path = OUTPUT / name
    path.write_text(json.dumps(result.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{path.relative_to(ROOT)}: {result.status}")


def make_pdf():
    path = ROOT / "examples" / "sample.pdf"
    pdf = canvas.Canvas(str(path), invariant=1)
    pdf.setTitle("Research Tools - Synthetic Extraction Sample")
    for number, title, passage in [
        (1, "Solar energy", "Solar panels convert sunlight into electricity."),
        (2, "Energy storage", "Batteries store energy for later use."),
    ]:
        pdf.setFillColorRGB(1, 1, 1)
        pdf.rect(0, 0, 596, 842, fill=1, stroke=0)
        pdf.setFillColorRGB(0, 0, 0)
        pdf.setFont("Helvetica-Bold", 18)
        pdf.drawString(60, 770, title)
        pdf.setFont("Helvetica", 11)
        pdf.drawString(60, 735, passage)
        pdf.drawString(60, 710, "Synthetic demonstration content; not a research source.")
        pdf.drawString(60, 50, f"Page {number}")
        pdf.showPage()
    pdf.save()
    return path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with ResearchClient(timeout=25, retries=1, download_dir=ROOT / "data" / "pdfs") as client:
        save("offline_pdf.json", client.extract_pdf(make_pdf(), paper_id="demo:solar-energy"))
        save("missing_file.json", client.extract_pdf(ROOT / "examples" / "missing.pdf"))
        if args.live:
            import os
            client.http.email = os.getenv("CROSSREF_EMAIL")
            search = client.search("attention is all you need", limit=2)
            save("live_search.json", search)
            save("live_doi.json", client.lookup_doi("10.1038/nphys1170"))
            available = next((p for p in search.papers if p.pdf_url and p.source == "arxiv"), None)
            if available:
                save("live_pdf.json", client.fetch_and_extract(available))
            else:
                download = client.download_pdf(url="https://arxiv.org/pdf/1706.03762")
                save("live_pdf.json", client.extract_pdf(download.path, paper_id="arxiv:1706.03762")
                     if download.status == "ok" else download)
        else:
            fixtures = ROOT / "tests" / "fixtures"
            papers = parse_arxiv((fixtures / "arxiv.xml").read_bytes())
            record = json.loads((fixtures / "crossref.json").read_text())["message"]["items"][0]
            papers.append(parse_crossref_item(record))
            save("fixture_search.json", ToolResult("ok", papers=deduplicate(papers), warnings=[
                "Synthetic fixture response demonstrating normalization and deduplication; not a live API search."
            ]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
