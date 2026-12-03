from pypdf import PdfReader, PdfWriter
from pypdf.constants import PageLabelStyle

from research_tools import extract_pdf


def test_pages_chunks_and_offsets(sample_pdf):
    result = extract_pdf(sample_pdf, paper_id="paper:test", chunk_size=25, overlap=5)
    assert result.status == "ok"
    doc = result.document
    assert doc.page_count == 2
    assert "solar panels" in doc.pages[0].text
    assert "batteries" in doc.pages[1].text
    assert len(doc.sha256) == 64
    for chunk in doc.chunks:
        page = doc.pages[chunk.page_number - 1]
        assert chunk.text == page.text[chunk.start_char:chunk.end_char]
        assert chunk.paper_id == "paper:test"
        assert chunk.page_label == str(chunk.page_number)
    assert doc.chunks[1].start_char == doc.chunks[0].end_char - 5


def test_physical_page_and_printed_label_differ(sample_pdf, tmp_path):
    writer = PdfWriter(clone_from=sample_pdf)
    writer.set_page_label(0, 1, style=PageLabelStyle.LOWERCASE_ROMAN)
    path = tmp_path / "roman.pdf"
    writer.write(path)
    result = extract_pdf(path)
    assert result.document.pages[1].page_number == 2
    assert result.document.pages[1].page_label == "ii"


def test_encrypted_pdf(sample_pdf, tmp_path):
    writer = PdfWriter(clone_from=sample_pdf)
    writer.encrypt("secret", algorithm="RC4-128")
    path = tmp_path / "locked.pdf"
    writer.write(path)
    assert extract_pdf(path).errors[0].code == "encrypted_pdf"
    assert extract_pdf(path, password="wrong").errors[0].code == "encrypted_pdf"
    assert extract_pdf(path, password="secret").status == "ok"


def test_blank_and_partial_documents(sample_pdf, tmp_path):
    path = tmp_path / "blank.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=600, height=800)
    writer.write(path)
    result = extract_pdf(path)
    assert result.errors[0].code == "no_extractable_text"
    assert result.document.pages[0].status == "no_text"
    writer.add_page(PdfReader(sample_pdf).pages[0])
    writer.write(path)
    result = extract_pdf(path)
    assert result.status == "partial"
    assert result.document.chunks[0].page_number == 2


def test_corrupt_missing_and_limits(sample_pdf, tmp_path):
    assert extract_pdf(tmp_path / "missing.pdf").errors[0].code == "file_not_found"
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"not a PDF")
    assert extract_pdf(broken).errors[0].code == "invalid_pdf"
    broken.write_bytes(b"%PDF-1.7\nbroken")
    assert extract_pdf(broken).status == "error"
    assert extract_pdf(sample_pdf, max_bytes=2).errors[0].code == "too_large"
    assert extract_pdf(sample_pdf, max_pages=1).errors[0].code == "too_many_pages"
    assert extract_pdf(sample_pdf, chunk_size=10, overlap=10).errors[0].code == "invalid_input"


def test_offline_identity_stable(sample_pdf):
    first, second = extract_pdf(sample_pdf), extract_pdf(sample_pdf)
    assert first.document.paper_id == second.document.paper_id
    assert first.document.paper_id.startswith("local:")


def test_missing_page_label_falls_back_to_physical_page_number(sample_pdf, monkeypatch):
    monkeypatch.setattr(
        "research_tools.pdf.PdfReader.page_labels",
        property(lambda _reader: ["I"]),
    )
    result = extract_pdf(sample_pdf)
    assert result.document.pages[0].page_label == "I"
    assert result.document.pages[1].page_number == 2
    assert result.document.pages[1].page_label == "2"
