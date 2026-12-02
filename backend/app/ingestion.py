"""Document parsing and chunking.

Supported inputs: PDF (text layer via pypdf), Markdown and plain text.

Chunking strategy (structure-aware):
1. Markdown is split on headings so every chunk knows which section it came
   from. PDFs are processed page by page so citations can point to a page.
2. Long sections are packed paragraph-by-paragraph (then sentence-by-sentence)
   into chunks of about ``chunk_chars`` characters with ``overlap`` characters
   carried over, so a fact near a boundary appears in both neighbours.
3. Every chunk is embedded together with "<document title> > <section>" so that
   short chunks keep their context (e.g. a FAQ answer keeps its question).
"""

from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass, field

from pypdf import PdfReader

SUPPORTED_EXTENSIONS = {".pdf", ".md", ".markdown", ".txt"}


class IngestionError(ValueError):
    """Raised for documents that cannot be processed (bad type, no text, ...)."""


@dataclass
class Section:
    page: int | None
    heading: str
    text: str


@dataclass
class Chunk:
    seq: int
    page: int | None
    section: str
    text: str

    def embedding_text(self, title: str) -> str:
        head = f"{title} > {self.section}" if self.section else title
        return f"{head}\n{self.text}"


@dataclass
class ParsedDocument:
    filename: str
    title: str
    doc_type: str
    sha256: str
    pages: int
    chunks: list[Chunk] = field(default_factory=list)


_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
# split after ., ! or ? that ends a word of 2+ chars (so "4." list markers are not split)
_SENTENCE_SPLIT = re.compile(r"(?<=\w\w[.!?])\s+(?=[A-Z0-9(\"'])")
_PDF_HEADING = re.compile(r"^\d+(?:\.\d+)*\.?\s+[A-Z][^\n]{2,80}$")
_TABLE_SEP = re.compile(r"^\|?\s*:?-{3,}")


def _clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace(chr(0xA0), " ")  # non-breaking space
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def flatten_tables(text: str) -> str:
    """Rewrite Markdown tables as one 'Header: value; ...' line per row.

    Embedding models and the extractive answerer handle self-describing rows far
    better than bare pipe-delimited cells."""
    lines = text.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        if lines[i].lstrip().startswith("|") and i + 1 < len(lines) and _TABLE_SEP.match(lines[i + 1].strip()):
            header = _cells(lines[i])
            i += 2
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                row = _cells(lines[i])
                out.append("; ".join(f"{h}: {v}" for h, v in zip(header, row)) + ".")
                i += 1
            continue
        out.append(lines[i])
        i += 1
    return "\n".join(out)


def parse_markdown(text: str, fallback_title: str) -> tuple[str, list[Section]]:
    text = flatten_tables(text)
    title = fallback_title
    sections: list[Section] = []
    heading = ""
    buf: list[str] = []

    def flush() -> None:
        body = _clean("\n".join(buf))
        if body:
            sections.append(Section(page=None, heading=heading, text=body))
        buf.clear()

    for line in text.splitlines():
        m = _HEADING.match(line.strip())
        if m:
            level, label = len(m.group(1)), m.group(2).strip()
            if level == 1 and title == fallback_title:
                flush()
                title = label
                continue
            flush()
            heading = label
            continue
        buf.append(line)
    flush()
    return title, sections


def parse_pdf(data: bytes, fallback_title: str) -> tuple[str, list[Section], int]:
    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:  # pypdf raises many types for corrupt files
        raise IngestionError(f"Could not read PDF: {exc}") from exc
    if reader.is_encrypted:
        raise IngestionError("Encrypted PDFs are not supported.")
    title = fallback_title
    meta_title = (reader.metadata.title if reader.metadata else None) or ""
    if meta_title.strip():
        title = meta_title.strip()
    pages_lines = [[ln.strip() for ln in (pg.extract_text() or "").splitlines() if ln.strip()] for pg in reader.pages]
    # Lines repeated on several pages are running headers/footers: keep them once.
    counts: dict[str, int] = {}
    for lines in pages_lines:
        for ln in set(lines):
            key = ln.replace("(continued)", "").strip()
            counts[key] = counts.get(key, 0) + 1
    seen_repeated: set[str] = set()
    sections: list[Section] = []
    for page_no, lines in enumerate(pages_lines, start=1):
        kept = []
        for ln in lines:
            key = ln.replace("(continued)", "").strip()
            if len(pages_lines) > 1 and counts.get(key, 0) > 1:
                if key in seen_repeated:
                    continue
                seen_repeated.add(key)
            kept.append(ln)
        sections.extend(_pdf_page_sections(kept, page_no))
    return title, sections, len(reader.pages)


def _pdf_page_sections(lines: list[str], page_no: int) -> list[Section]:
    """Split a PDF page on numbered headings ("4. Cooling-off period") and reflow
    hard-wrapped lines into paragraphs."""
    sections: list[Section] = []
    heading, body = "", []

    def flush() -> None:
        text = _clean(" ".join(body))
        if text:
            sections.append(Section(page=page_no, heading=heading, text=text))
        body.clear()

    for ln in lines:
        if _PDF_HEADING.match(ln) and not ln.endswith("."):
            flush()
            heading = ln
        else:
            body.append(ln)
    flush()
    return sections


def _split_long(text: str, size: int, overlap: int) -> list[str]:
    """Pack paragraphs (or sentences, for very long paragraphs) into ~size chunks."""
    if len(text) <= size:
        return [text]
    units: list[str] = []
    for para in [p.strip() for p in text.split("\n\n") if p.strip()]:
        if len(para) <= size:
            units.append(para)
        else:
            units.extend(s.strip() for s in _SENTENCE_SPLIT.split(para) if s.strip())

    chunks: list[str] = []
    current = ""
    for unit in units:
        candidate = f"{current}\n\n{unit}" if current else unit
        if len(candidate) <= size or not current:
            current = candidate
            continue
        chunks.append(current)
        tail = current[-overlap:] if overlap else ""
        # start the overlap at a word boundary
        tail = tail[tail.find(" ") + 1 :] if " " in tail else tail
        current = f"{tail}\n\n{unit}" if tail else unit
    if current:
        chunks.append(current)
    return chunks


def chunk_sections(sections: list[Section], size: int, overlap: int) -> list[Chunk]:
    chunks: list[Chunk] = []
    for sec in sections:
        for piece in _split_long(sec.text, size, overlap):
            chunks.append(Chunk(seq=len(chunks), page=sec.page, section=sec.heading, text=piece))
    return chunks


def parse_document(filename: str, data: bytes, chunk_chars: int = 900, overlap: int = 150) -> ParsedDocument:
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in SUPPORTED_EXTENSIONS:
        raise IngestionError(f"Unsupported file type '{ext or filename}'. Use PDF, Markdown or TXT.")
    if not data:
        raise IngestionError("The file is empty.")

    fallback_title = re.sub(r"[-_]+", " ", filename.rsplit(".", 1)[0]).strip().title()
    sha = hashlib.sha256(data).hexdigest()

    if ext == ".pdf":
        title, sections, pages = parse_pdf(data, fallback_title)
        doc_type = "pdf"
    else:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise IngestionError("Text files must be UTF-8 encoded.") from exc
        if ext == ".txt":
            title, sections = fallback_title, [Section(page=None, heading="", text=_clean(text))]
        else:
            title, sections = parse_markdown(text, fallback_title)
        pages = 1
        doc_type = "markdown" if ext != ".txt" else "text"

    chunks = chunk_sections(sections, chunk_chars, overlap)
    if not chunks:
        raise IngestionError(
            "No extractable text was found. Scanned PDFs need OCR, which this demo does not include."
        )
    return ParsedDocument(filename=filename, title=title, doc_type=doc_type, sha256=sha, pages=pages, chunks=chunks)
