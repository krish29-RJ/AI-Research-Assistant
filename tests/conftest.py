from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

import pytest
from reportlab.pdfgen import canvas


@pytest.fixture
def fixture_dir():
    return Path(__file__).parent / "fixtures"


@pytest.fixture
def sample_pdf(tmp_path):
    path = tmp_path / "sample.pdf"
    pdf = canvas.Canvas(str(path), invariant=1)
    pdf.drawString(72, 740, "Page one: solar panels convert sunlight to electricity.")
    pdf.showPage()
    pdf.drawString(72, 740, "Page two: batteries store energy for later use.")
    pdf.save()
    return path


def response(status=200, body=b"", headers=None, url="https://example.org/paper.pdf"):
    result = Mock()
    result.status_code = status
    result.headers = headers or {}
    result.url = url
    result.iter_content.side_effect = lambda _: iter([body])
    return result
