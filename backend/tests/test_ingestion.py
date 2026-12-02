from pathlib import Path

import pytest

from app.ingestion import IngestionError, chunk_sections, Section, flatten_tables, parse_document

KB = Path(__file__).resolve().parents[2] / "knowledge_base" / "source"


def test_markdown_sections_keep_headings_and_title():
    doc = parse_document("guide.md", b"# My Guide\n\n## Scope\nApplies to all.\n\n## Limits\nRM 5,000 maximum.\n")
    assert doc.title == "My Guide"
    assert [c.section for c in doc.chunks] == ["Scope", "Limits"]
    assert doc.chunks[1].embedding_text(doc.title).startswith("My Guide > Limits")


def test_tables_are_flattened_to_self_describing_rows():
    out = flatten_tables("| Channel | Cut-off |\n|---|---|\n| RENTAS | 3:00 pm |\n")
    assert out.strip() == "Channel: RENTAS; Cut-off: 3:00 pm."


def test_pdf_pages_are_split_on_numbered_headings_with_page_numbers():
    data = (KB / "business-email-compromise-advisory.pdf").read_bytes()
    doc = parse_document("bec.pdf", data)
    assert doc.doc_type == "pdf" and doc.pages == 2
    sections = {c.section: c.page for c in doc.chunks}
    assert sections["4. Required actions for Anggerik Bank staff"] == 2
    assert sections["1. What is business email compromise?"] == 1
    # running header repeated on page 2 is removed
    assert sum("FICTIONAL DOCUMENT" in c.text for c in doc.chunks) == 1


def test_long_sections_are_chunked_with_overlap():
    para = " ".join(f"Sentence number {i} explains a rule." for i in range(80))
    chunks = chunk_sections([Section(page=None, heading="Long", text=para)], size=300, overlap=60)
    assert len(chunks) > 3
    assert all(len(c.text) <= 300 + 60 + 50 for c in chunks)
    # overlap: the start of each chunk repeats text from the end of the previous one
    assert chunks[1].text.split()[0] in chunks[0].text


@pytest.mark.parametrize(
    "name,data,msg",
    [
        ("virus.exe", b"MZ", "Unsupported file type"),
        ("empty.md", b"", "empty"),
        ("latin.txt", "café".encode("latin-1"), "UTF-8"),
        ("broken.pdf", b"%PDF-1.4 not really a pdf", "PDF"),
    ],
)
def test_invalid_documents_are_rejected(name, data, msg):
    with pytest.raises(IngestionError, match=msg):
        parse_document(name, data)
