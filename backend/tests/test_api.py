from __future__ import annotations

from conftest import SAMPLE_AR, SAMPLE_EN


def _ingest(client, filename="policy.txt", content=SAMPLE_EN, content_type="text/plain"):
    return client.post(
        "/api/v1/documents/ingest",
        files={"file": (filename, content.encode("utf-8"), content_type)},
    )


def test_ingest_list_and_detail(client):
    client, _app = client
    response = _ingest(client)
    assert response.status_code == 201
    payload = response.json()
    doc_id = payload["document"]["id"]
    assert payload["deduplicated"] is False
    assert payload["document"]["chunk_count"] >= 3

    duplicate = _ingest(client)
    assert duplicate.status_code == 201
    assert duplicate.json()["deduplicated"] is True
    assert duplicate.json()["document"]["id"] == doc_id

    listing = client.get("/api/v1/documents")
    assert listing.status_code == 200
    assert listing.json()["total"] == 1

    detail = client.get(f"/api/v1/documents/{doc_id}")
    assert detail.status_code == 200
    chunks = detail.json()["chunks"]
    assert chunks
    assert chunks[0]["page"] == 1
    assert chunks[0]["section"]

    page = client.get(f"/api/v1/documents/{doc_id}/pages/1")
    assert page.status_code == 200
    assert page.json()["blocks"]
    assert page.json()["chunk_ids"]


def test_evaluate_returns_grounded_findings_and_headers(client):
    client, _app = client
    doc_id = _ingest(client).json()["document"]["id"]
    response = client.post(
        "/api/v1/compliance/evaluate",
        json={
            "query": "Does the policy require encryption at rest?",
            "doc_ids": [doc_id],
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "verified"
    assert payload["language"] == "en"
    assert payload["direction"] == "ltr"
    assert payload["findings"][0]["status"] == "compliant"
    assert payload["findings"][0]["citations"][0]["page"] == 1
    assert payload["citations"]
    assert payload["grounding"]["verified"] is True
    assert payload["retrieval_trace"]["counts"]["final"] > 0
    assert response.headers["X-Evaluation-Id"] == payload["evaluation_id"]
    assert response.headers["X-Trace-Id"].startswith("tr_")
    assert "X-Request-Id" in response.headers

    stored = client.get(f"/api/v1/compliance/evaluations/{payload['evaluation_id']}")
    assert stored.status_code == 200
    assert stored.json()["summary"] == payload["summary"]


def test_evaluate_can_omit_trace_and_supports_rtl(client):
    client, _app = client
    doc_id = _ingest(client, "policy_ar.txt", SAMPLE_AR).json()["document"]["id"]
    response = client.post(
        "/api/v1/compliance/evaluate",
        json={
            "query": "هل يجب الإبلاغ عن اختراق البيانات؟",
            "doc_ids": [doc_id],
            "include_trace": False,
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["language"] == "ar"
    assert payload["direction"] == "rtl"
    assert payload["findings"][0]["status"] == "compliant"
    assert payload["retrieval_trace"] == {}
    assert payload["citations"][0]["language"] in ("ar", "mixed")


def test_api_validation_and_missing_resources(client):
    client, _app = client
    assert client.get("/api/v1/documents/does-not-exist").status_code == 404
    short_query = client.post("/api/v1/compliance/evaluate", json={"query": "a"})
    assert short_query.status_code == 422
    unknown_doc = client.post(
        "/api/v1/compliance/evaluate",
        json={"query": "Is encryption required?", "doc_ids": ["missing"]},
    )
    assert unknown_doc.status_code == 404
    assert unknown_doc.json()["detail"]["code"] == "document_not_found"
    unsupported = client.post(
        "/api/v1/documents/ingest",
        files={"file": ("malware.exe", b"MZ", "application/octet-stream")},
    )
    assert unsupported.status_code == 422
    assert unsupported.json()["detail"]["code"] == "document_parse_failed"


def test_pdf_page_preview_and_source_file(client, pdf_bytes):
    client, _app = client
    response = client.post(
        "/api/v1/documents/ingest",
        files={"file": ("security.pdf", pdf_bytes, "application/pdf")},
    )
    assert response.status_code == 201
    doc_id = response.json()["document"]["id"]
    assert response.json()["document"]["page_count"] == 2

    page = client.get(f"/api/v1/documents/{doc_id}/pages/1")
    assert page.status_code == 200
    assert page.json()["width"] > 0
    assert page.json()["blocks"]

    image = client.get(f"/api/v1/documents/{doc_id}/pages/1/image?dpi=96")
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"
    assert image.content.startswith(b"\x89PNG")

    source = client.get(f"/api/v1/documents/{doc_id}/file")
    assert source.status_code == 200
    assert source.headers["content-type"] == "application/pdf"
    assert source.content.startswith(b"%PDF")


def test_cors_preflight(client):
    client, _app = client
    response = client.options(
        "/api/v1/documents",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:3000"
