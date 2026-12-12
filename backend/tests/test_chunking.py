from __future__ import annotations

from app.core.chunking import BilingualChunker, is_heading_text
from app.parsing.base import Block, ParsedDocument, ParsedPage


def _document() -> ParsedDocument:
    page_one = ParsedPage(
        number=1,
        width=595,
        height=842,
        blocks=[
            Block(text="Article 1 Data Protection", page=1, bbox=[50, 50, 400, 70], kind="heading"),
            Block(
                text="All customer data must be encrypted at rest. Personal data must not be transferred without consent.",
                page=1,
                bbox=[50, 80, 550, 130],
            ),
            Block(
                text="Article 2 Retention",
                page=1,
                bbox=[50, 150, 400, 170],
                kind="heading",
            ),
            Block(
                text="Records shall be deleted after 24 months.",
                page=1,
                bbox=[50, 180, 550, 210],
            ),
            Block(
                text="Control | Requirement\nEncryption | AES-256",
                page=1,
                bbox=[50, 230, 550, 300],
                kind="table",
                table=[["Control", "Requirement"], ["Encryption", "AES-256"]],
            ),
        ],
    )
    page_two = ParsedPage(
        number=2,
        blocks=[
            Block(text="Article 3 Audit", page=2, bbox=[50, 50, 400, 70], kind="heading"),
            Block(text="Audit logs must be retained for one year.", page=2, bbox=[50, 80, 550, 110]),
        ],
    )
    return ParsedDocument(pages=[page_one, page_two], language="en")


def test_heading_detection_avoids_multiline_prose():
    assert is_heading_text("Article 4 Security")
    assert is_heading_text("المادة ٤ الأمن السيبراني")
    assert not is_heading_text("Article 4 Security\nAll systems must be patched.")
    assert not is_heading_text("This is a long normal paragraph that should not be a heading at all.")


def test_chunker_preserves_page_section_clause_bbox_and_anchors():
    chunks = BilingualChunker().chunk(_document())
    assert chunks
    first = chunks[0]
    assert first.page == 1
    assert first.section == "Article 1 Data Protection"
    assert first.clause == "Article 1 Data Protection"
    assert first.bbox is not None
    assert first.anchors and first.anchors[0]["bbox"]
    assert "encrypted at rest" in first.text

    retention = [chunk for chunk in chunks if "24 months" in chunk.text]
    assert retention and retention[0].section == "Article 2 Retention"
    assert all(chunk.page in (1, 2) for chunk in chunks)
    assert any(chunk.page == 2 for chunk in chunks)


def test_chunker_preserves_table_structure():
    chunks = BilingualChunker().chunk(_document())
    tables = [chunk for chunk in chunks if chunk.is_table]
    assert len(tables) == 1
    assert tables[0].table_data == [["Control", "Requirement"], ["Encryption", "AES-256"]]
    assert "Encryption | AES-256" in tables[0].text


def test_chunker_does_not_cross_pages():
    chunks = BilingualChunker(target_chars=200, max_chars=280, overlap_chars=40).chunk(_document())
    for chunk in chunks:
        assert chunk.page in (1, 2)
    page_two = [chunk for chunk in chunks if chunk.page == 2]
    assert page_two and all("Audit" in chunk.text for chunk in page_two)


def test_long_text_splits_into_multiple_chunks():
    text = " ".join(["This policy clause explains data handling obligations in detail."] * 40)
    document = ParsedDocument(
        pages=[
            ParsedPage(
                number=1,
                blocks=[Block(text=text, page=1, bbox=[0, 0, 500, 700], kind="paragraph")],
            )
        ]
    )
    chunks = BilingualChunker(target_chars=400, max_chars=600, overlap_chars=60).chunk(document)
    assert len(chunks) > 1
    assert all(chunk.page == 1 for chunk in chunks)
    assert all(len(chunk.text) <= 750 for chunk in chunks)


def test_arabic_chunk_language_is_detected():
    document = ParsedDocument(
        pages=[
            ParsedPage(
                number=1,
                blocks=[
                    Block(text="المادة ١ حماية البيانات", page=1, kind="heading"),
                    Block(
                        text="يجب تشفير البيانات الشخصية أثناء التخزين باستخدام AES-256.",
                        page=1,
                        bbox=[0, 0, 500, 700],
                    ),
                ],
            )
        ],
        language="ar",
    )
    chunks = BilingualChunker().chunk(document)
    assert any(chunk.language in ("ar", "mixed") for chunk in chunks)
