"""Extract physical pages and evidence chunks without losing page provenance."""
import hashlib
import re
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from .models import Chunk, Document, Page, ToolError, ToolResult


def extract_pdf(path, *, paper_id=None, password=None, chunk_size=1800, overlap=200,
                max_bytes=50 * 1024 * 1024, max_pages=1000):
    if chunk_size < 1 or overlap < 0 or overlap >= chunk_size or max_bytes < 1 or max_pages < 1:
        return ToolResult("error", errors=[ToolError("invalid_input", "Invalid extraction limits or chunk overlap")])
    try:
        path = Path(path).expanduser().resolve()
        if path.stat().st_size > max_bytes:
            return ToolResult("error", errors=[ToolError("too_large", f"PDF exceeds {max_bytes} bytes")])
        content = path.read_bytes()
        if b"%PDF-" not in content[:1024]:
            return ToolResult("error", errors=[ToolError("invalid_pdf", "File has no PDF header")])
        digest = hashlib.sha256(content).hexdigest()
        identity = paper_id or "local:" + digest
        reader = PdfReader(path)
        if reader.is_encrypted and (not password or not reader.decrypt(password)):
            return ToolResult("error", errors=[ToolError("encrypted_pdf", "PDF requires a valid password")])
        if len(reader.pages) > max_pages:
            return ToolResult("error", errors=[ToolError("too_many_pages", f"PDF exceeds {max_pages} pages")])
        try:
            labels = reader.page_labels
        except Exception:
            labels = [str(i + 1) for i in range(len(reader.pages))]
        pages, chunks, errors, warnings = [], [], [], []
        for number, page in enumerate(reader.pages, start=1):
            label = str(labels[number - 1]) if number - 1 < len(labels) else str(number)
            try:
                text = page.extract_text() or ""
                state = "ok" if text.strip() else "no_text"
            except Exception as exc:
                text, state = "", "error"
                errors.append(ToolError("page_extraction_failed", f"Page {number}: {exc}", identity))
            pages.append(Page(number, label, text, state))
            if state == "no_text":
                warnings.append(f"Page {number} has no extractable text; it may be blank or require OCR.")
            if not text.strip():
                continue
            start = 0
            while start < len(text):
                target_end = min(start + chunk_size, len(text))
                end = target_end
                if target_end < len(text):
                    # Prefer a paragraph or sentence boundary near the target;
                    # fall back to whitespace to avoid cutting a word in half.
                    lower_bound = start + max(1, int(chunk_size * 0.60))
                    boundary_candidates = []
                    boundary_region = text[lower_bound:target_end]
                    # Prefer paragraph boundaries, then sentence endings, then
                    # ordinary whitespace as a final safe fallback.
                    for pattern in (r"\n\s*\n", r"(?<=[.!?])\s+", r"\s+"):
                        matches = list(re.finditer(pattern, boundary_region))
                        if matches:
                            boundary_candidates = [lower_bound + match.end() for match in matches]
                            break
                    if boundary_candidates:
                        end = boundary_candidates[-1]
                if end <= start:
                    end = target_end
                chunks.append(Chunk(f"{identity}:p{number}:c{start}", identity, number, label,
                                    start, end, text[start:end]))
                if end >= len(text):
                    break
                next_start = max(start + 1, end - overlap)
                # Move overlap start to the next word boundary, retaining the
                # offsets so each chunk remains traceable to the original page.
                while next_start < end and text[next_start].isspace():
                    next_start += 1
                start = next_start
        document = Document(identity, str(path), digest, len(pages), pages, chunks)
        if not chunks:
            errors.append(ToolError("no_extractable_text", "No text extracted; OCR may be required", identity))
            return ToolResult("error", document=document, errors=errors, warnings=warnings)
        return ToolResult("partial" if errors or warnings else "ok", document=document,
                          errors=errors, warnings=warnings)
    except FileNotFoundError:
        return ToolResult("error", errors=[ToolError("file_not_found", "PDF file does not exist")])
    except (OSError, ValueError, PyPdfError, RuntimeError) as exc:
        return ToolResult("error", errors=[ToolError("invalid_pdf", f"Cannot read PDF: {exc}")])
