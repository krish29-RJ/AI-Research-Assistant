"""JSON-serializable contracts shared with the backend and verification modules."""
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class ToolError:
    code: str
    message: str
    source: str | None = None
    retryable: bool = False


@dataclass
class Paper:
    paper_id: str
    title: str
    authors: list[str]
    published: str | None
    source: str
    url: str
    doi: str | None = None
    abstract: str | None = None
    pdf_url: str | None = None
    journal: str | None = None
    item_type: str | None = None


@dataclass
class Page:
    page_number: int  # Physical, one-based PDF page, never inferred from text.
    page_label: str
    text: str
    status: str = "ok"


@dataclass
class Chunk:
    chunk_id: str
    paper_id: str
    page_number: int
    page_label: str
    start_char: int
    end_char: int
    text: str


@dataclass
class Document:
    paper_id: str
    path: str
    sha256: str
    page_count: int
    pages: list[Page]
    chunks: list[Chunk]


@dataclass
class ToolResult:
    status: str  # ok, empty, partial, error
    papers: list[Paper] = field(default_factory=list)
    document: Document | None = None
    path: str | None = None
    errors: list[ToolError] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
