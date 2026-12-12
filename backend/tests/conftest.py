from __future__ import annotations

import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.runtime import Runtime

SAMPLE_EN = """Article 1 Data Protection
All customer data must be encrypted at rest using AES-256. Personal data must not be transferred outside the region without prior consent.

Article 2 Breach Notification
The controller must notify the supervisory authority within 72 hours of becoming aware of a personal data breach.

Article 3 Retention
Personal data shall be deleted after 24 months unless a legal obligation requires longer retention.
"""

SAMPLE_AR = """المادة ١ حماية البيانات
يجب تشفير البيانات الشخصية أثناء التخزين باستخدام AES-256، ولا يجوز نقلها خارج المملكة دون موافقة صريحة.

المادة ٢ الإبلاغ عن الاختراق
يجب على المسؤول إبلاغ الجهة المختصة خلال ٧٢ ساعة من اكتشاف اختراق البيانات الشخصية.

المادة ٣ الاحتفاظ بالبيانات
يتم حذف البيانات الشخصية بعد ٢٤ شهراً ما لم يوجد التزام قانوني يقتضي مدة أطول.
"""


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        data_dir=tmp_path,
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        embedding_provider="hashing",
        reranker_provider="heuristic",
        llm_provider="fake",
        ocr_enabled=False,
        langfuse_public_key="",
        langfuse_secret_key="",
        refine_max_iterations=1,
        chunk_target_chars=700,
        chunk_max_chars=1100,
    )


@pytest.fixture()
def runtime(settings: Settings) -> Runtime:
    instance = Runtime(settings)
    assert instance.ensure_initialized(), instance.init_error
    yield instance
    instance.close()


@pytest.fixture()
def client(settings: Settings):
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client, app


@pytest.fixture()
def ingested_en(runtime: Runtime) -> dict:
    return runtime.ingestion.ingest_upload("policy_en.txt", SAMPLE_EN.encode("utf-8"), "text/plain")


@pytest.fixture()
def ingested_ar(runtime: Runtime) -> dict:
    return runtime.ingestion.ingest_upload("policy_ar.txt", SAMPLE_AR.encode("utf-8"), "text/plain")


@pytest.fixture()
def pdf_bytes() -> bytes:
    return make_pdf_bytes()


def make_pdf_bytes() -> bytes:
    import pymupdf as fitz

    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "Article 1 Security", fontsize=16)
    page.insert_text((72, 110), "All data must be encrypted at rest.", fontsize=11)
    second = document.new_page()
    second.insert_text((72, 72), "Article 2 Retention", fontsize=16)
    second.insert_text((72, 110), "Records shall be deleted after 24 months.", fontsize=11)
    buffer = io.BytesIO()
    document.save(buffer)
    document.close()
    return buffer.getvalue()
