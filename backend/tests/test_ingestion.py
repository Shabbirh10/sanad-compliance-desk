from __future__ import annotations

import pytest

from app.parsing.base import ParseError
from app.runtime import Runtime


def test_ingest_english_document(runtime: Runtime, ingested_en: dict):
    assert ingested_en["deduplicated"] is False
    document = ingested_en["document"]
    assert document["language"] == "en"
    assert document["page_count"] == 1
    assert document["chunk_count"] >= 3
    detail = runtime.ingestion.get_document(document["id"])
    sections = {chunk["section"] for chunk in detail["chunks"]}
    assert "Article 1 Data Protection" in sections
    assert "Article 3 Retention" in sections
    assert all(chunk["page"] == 1 for chunk in detail["chunks"])
    assert any("AES-256" in chunk["text"] for chunk in detail["chunks"])


def test_ingest_arabic_document(runtime: Runtime, ingested_ar: dict):
    document = ingested_ar["document"]
    assert document["language"] == "ar"
    detail = runtime.ingestion.get_document(document["id"])
    assert any("البيانات الشخصية" in chunk["text"] for chunk in detail["chunks"])
    assert all(chunk["language"] in ("ar", "mixed") for chunk in detail["chunks"])


def test_duplicate_upload_is_deduplicated(runtime: Runtime, ingested_en: dict):
    from conftest import SAMPLE_EN

    duplicate = runtime.ingestion.ingest_upload(
        "renamed.txt", SAMPLE_EN.encode("utf-8"), "text/plain"
    )
    assert duplicate["deduplicated"] is True
    assert duplicate["document"]["id"] == ingested_en["document"]["id"]
    documents, total = runtime.store.list_documents()
    assert total == 1


def test_pdf_ingestion_preserves_bbox_and_renders_page(runtime: Runtime, pdf_bytes: bytes):
    result = runtime.ingestion.ingest_upload("security.pdf", pdf_bytes, "application/pdf")
    document = result["document"]
    assert document["page_count"] == 2
    detail = runtime.ingestion.get_document(document["id"])
    assert detail["chunks"]
    assert all(chunk["bbox"] for chunk in detail["chunks"])
    assert any(chunk["anchors"] for chunk in detail["chunks"])

    page = runtime.ingestion.get_page(document["id"], 1)
    assert page["page"] == 1
    assert page["width"] > 0
    assert page["blocks"]
    assert page["chunk_ids"]

    image = runtime.ingestion.page_image(document["id"], 1, dpi=96)
    assert image.startswith(b"\x89PNG")


def test_page_out_of_range(runtime: Runtime, ingested_en: dict, pdf_bytes: bytes):
    from app.services.ingestion import PageNotFound

    result = runtime.ingestion.ingest_upload("security.pdf", pdf_bytes, "application/pdf")
    with pytest.raises(PageNotFound):
        runtime.ingestion.get_page(result["document"]["id"], 99)


def test_unsupported_and_empty_uploads(runtime: Runtime):
    with pytest.raises(ParseError):
        runtime.ingestion.ingest_upload("script.exe", b"MZ...", "application/octet-stream")
    with pytest.raises(ParseError):
        runtime.ingestion.ingest_upload("empty.txt", b"", "text/plain")


def test_upload_size_limit(runtime: Runtime):
    from app.services.ingestion import UploadTooLarge

    runtime.settings.max_upload_mb = 0
    with pytest.raises(UploadTooLarge):
        runtime.ingestion.ingest_upload("big.txt", b"some content", "text/plain")
