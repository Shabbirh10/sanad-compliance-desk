from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

Language = Literal["ar", "en", "mixed"]
FindingStatus = Literal["compliant", "non_compliant", "unclear"]
RiskLevel = Literal["low", "medium", "high", "critical"]
EvidenceStatus = Literal["sufficient", "partial", "insufficient_evidence"]


class Check(BaseModel):
    id: str
    requirement: str
    keywords: list[str] = Field(default_factory=list)


class Plan(BaseModel):
    language: Language
    checks: list[Check] = Field(default_factory=list, min_length=1)
    search_terms: list[str] = Field(default_factory=list)
    locale: Language = "en"


class DraftCitation(BaseModel):
    chunk_id: str
    quote: str = ""


class DraftFinding(BaseModel):
    id: str
    requirement: str
    status: FindingStatus
    rationale: str
    risk_level: RiskLevel = "medium"
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    citations: list[DraftCitation] = Field(default_factory=list)
    remediation: str | None = None


class AnalysisResult(BaseModel):
    summary: str
    findings: list[DraftFinding] = Field(default_factory=list)


class Citation(BaseModel):
    chunk_id: str
    doc_id: str
    doc_filename: str | None = None
    page: int = 1
    section: str | None = None
    clause: str | None = None
    quote: str
    bbox: list[float] | None = None
    language: Language | None = None
    is_table: bool = False
    score: float | None = None


class Finding(BaseModel):
    id: str
    requirement: str
    status: FindingStatus
    rationale: str
    risk_level: RiskLevel
    confidence: float
    citations: list[Citation] = Field(default_factory=list)
    remediation: str | None = None
    evidence_status: EvidenceStatus = "sufficient"


class GroundingReport(BaseModel):
    verified: bool
    status: Literal["verified", "insufficient_evidence", "no_findings"]
    checked_findings: int = 0
    checked_citations: int = 0
    supported_citations: int = 0
    support_ratio: float = 0.0
    unsupported: list[dict[str, Any]] = Field(default_factory=list)
    insufficient_evidence_finding_ids: list[str] = Field(default_factory=list)
    refined: bool = False
    iterations: int = 0
    notes: str = ""


class DocumentSummary(BaseModel):
    id: str
    filename: str
    content_type: str | None = None
    language: Language = "en"
    page_count: int = 0
    chunk_count: int = 0
    status: str = "ingested"
    created_at: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ChunkOut(BaseModel):
    id: str
    doc_id: str
    ordinal: int
    page: int
    section: str | None = None
    clause: str | None = None
    text: str
    language: Language = "en"
    token_count: int = 0
    bbox: list[float] | None = None
    anchors: list[dict[str, Any]] = Field(default_factory=list)
    is_table: bool = False
    table_data: list[list[str]] | None = None


class DocumentDetail(BaseModel):
    document: DocumentSummary
    chunks: list[ChunkOut] = Field(default_factory=list)


class DocumentListResponse(BaseModel):
    items: list[DocumentSummary]
    total: int
    limit: int
    offset: int


class IngestResponse(BaseModel):
    document: DocumentSummary
    deduplicated: bool = False
    warnings: list[str] = Field(default_factory=list)


class PageBlock(BaseModel):
    text: str
    bbox: list[float] | None = None
    kind: str = "paragraph"
    clause: str | None = None


class PageResponse(BaseModel):
    doc_id: str
    page: int
    width: float = 0.0
    height: float = 0.0
    ocr_used: bool = False
    blocks: list[PageBlock] = Field(default_factory=list)
    chunk_ids: list[str] = Field(default_factory=list)


class ComplianceRequest(BaseModel):
    query: str = Field(min_length=2, max_length=4000)
    doc_ids: list[str] | None = None
    thread_id: str | None = Field(default=None, max_length=128)
    include_trace: bool = True


class TokenUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    llm_calls: int = 0


class ComplianceResponse(BaseModel):
    evaluation_id: str
    thread_id: str
    query: str
    language: Language
    direction: Literal["rtl", "ltr"]
    status: Literal["verified", "insufficient_evidence", "no_findings"]
    summary: str
    findings: list[Finding] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    grounding: GroundingReport
    retrieval_trace: dict[str, Any] = Field(default_factory=dict)
    usage: TokenUsage = Field(default_factory=TokenUsage)
    latency_ms: int = 0
    model: str = "offline-extractive"


class ErrorBody(BaseModel):
    code: str
    message: str
    hint: str | None = None
