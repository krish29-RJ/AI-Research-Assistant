from reportlab.pdfgen import canvas

from core.offline_analyzer import OfflinePDFAnalyzer


class FakeEmbeddingClient:
    embedding_model = "all-minilm"

    def embed(self, texts):
        vectors = []
        for text in texts:
            lowered = text.casefold()
            if "vehicle fuel efficiency" in lowered or "automobiles" in lowered:
                vectors.append([1.0, 0.0])
            else:
                vectors.append([0.0, 1.0])
        return vectors


class UnavailableEmbeddingClient:
    embedding_model = "all-minilm"

    def embed(self, _texts):
        return None


def _create_two_topic_pdf(path):
    pdf = canvas.Canvas(str(path), invariant=1)
    pdf.drawString(
        72,
        740,
        "Automobiles can improve fuel use through efficient engines and aerodynamic design.",
    )
    pdf.showPage()
    pdf.drawString(
        72,
        740,
        "Quantum computers use qubits and quantum gates to manipulate information.",
    )
    pdf.showPage()
    pdf.save()


def test_semantic_search_retrieves_paraphrased_query_with_page_citation(tmp_path):
    pdf_path = tmp_path / "two-topics.pdf"
    _create_two_topic_pdf(pdf_path)
    analyzer = OfflinePDFAnalyzer(embedding_client=FakeEmbeddingClient())

    indexed = analyzer.index_pdf(str(pdf_path))
    results = analyzer.search_offline("vehicle fuel efficiency")

    assert indexed["success"] is True
    assert indexed["retrieval_mode"] == "semantic"
    assert results
    assert results[0].page_number == 1
    assert results[0].citation.startswith("two-topics.pdf, Page 1")
    assert "Automobiles" in results[0].excerpt
    assert analyzer.chunk_embeddings


def test_keyword_search_remains_available_without_embedding_model(tmp_path):
    pdf_path = tmp_path / "solar.pdf"
    pdf = canvas.Canvas(str(pdf_path), invariant=1)
    pdf.drawString(
        72,
        740,
        "Solar panels convert sunlight into electricity using photovoltaic cells.",
    )
    pdf.showPage()
    pdf.save()
    analyzer = OfflinePDFAnalyzer(embedding_client=UnavailableEmbeddingClient())

    indexed = analyzer.index_pdf(str(pdf_path))
    results = analyzer.search_offline("solar panels")

    assert indexed["success"] is True
    assert indexed["retrieval_mode"] == "keyword"
    assert any("ollama pull all-minilm" in warning for warning in indexed["warnings"])
    assert results
    assert results[0].page_number == 1


def test_clear_and_remove_pdf_discard_cached_embeddings(tmp_path):
    pdf_path = tmp_path / "solar.pdf"
    pdf = canvas.Canvas(str(pdf_path), invariant=1)
    pdf.drawString(
        72,
        740,
        "Solar panels convert sunlight into electricity using photovoltaic cells.",
    )
    pdf.showPage()
    pdf.save()
    analyzer = OfflinePDFAnalyzer(embedding_client=FakeEmbeddingClient())

    indexed = analyzer.index_pdf(str(pdf_path))
    assert indexed["retrieval_mode"] == "semantic"
    assert analyzer.chunk_embeddings

    assert analyzer.remove_pdf(str(pdf_path)) == 1
    assert analyzer.chunk_embeddings == {}

    assert analyzer.index_pdf(str(pdf_path))["retrieval_mode"] == "semantic"
    analyzer.clear()
    assert analyzer.chunk_embeddings == {}
