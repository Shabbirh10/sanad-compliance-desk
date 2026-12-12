export type Language = "ar" | "en" | "mixed";
export type Direction = "rtl" | "ltr";
export type FindingStatus = "compliant" | "non_compliant" | "unclear";
export type RiskLevel = "low" | "medium" | "high" | "critical";
export type EvidenceStatus = "sufficient" | "partial" | "insufficient_evidence";
export type EvaluationStatus = "verified" | "insufficient_evidence" | "no_findings";

export interface DocumentSummary {
  id: string;
  filename: string;
  content_type: string | null;
  language: Language;
  page_count: number;
  chunk_count: number;
  status: string;
  created_at: string | null;
  metadata: Record<string, unknown>;
}

export interface DocumentListResponse {
  items: DocumentSummary[];
  total: number;
  limit: number;
  offset: number;
}

export interface IngestResponse {
  document: DocumentSummary;
  deduplicated: boolean;
  warnings: string[];
}

export interface Citation {
  chunk_id: string;
  doc_id: string;
  doc_filename: string | null;
  page: number;
  section: string | null;
  clause: string | null;
  quote: string;
  bbox: [number, number, number, number] | number[] | null;
  language: Language | null;
  is_table: boolean;
  score?: number | null;
}

export interface Finding {
  id: string;
  requirement: string;
  status: FindingStatus;
  rationale: string;
  risk_level: RiskLevel;
  confidence: number;
  citations: Citation[];
  remediation: string | null;
  evidence_status: EvidenceStatus;
}

export interface GroundingReport {
  verified: boolean;
  status: EvaluationStatus;
  checked_findings: number;
  checked_citations: number;
  supported_citations: number;
  support_ratio: number;
  unsupported: Array<Record<string, unknown>>;
  insufficient_evidence_finding_ids: string[];
  refined: boolean;
  iterations: number;
  notes: string;
}

export interface TokenUsage {
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  llm_calls: number;
}

export interface RetrievalStage {
  chunk_id: string;
  rank: number;
  score: number;
}

export interface RetrievalTrace {
  query?: string;
  language?: Language;
  counts?: { dense?: number; lexical?: number; fused?: number; final?: number };
  timings_ms?: Record<string, number>;
  reranked?: RetrievalStage[];
  dense?: RetrievalStage[];
  lexical?: RetrievalStage[];
  fused?: RetrievalStage[];
  rrf_k?: number;
  [key: string]: unknown;
}

export interface ComplianceResponse {
  evaluation_id: string;
  thread_id: string;
  query: string;
  language: Language;
  direction: Direction;
  status: EvaluationStatus;
  summary: string;
  findings: Finding[];
  citations: Citation[];
  grounding: GroundingReport;
  retrieval_trace: RetrievalTrace;
  usage: TokenUsage;
  latency_ms: number;
  model: string;
}

export interface PageBlock {
  text: string;
  bbox: number[] | null;
  kind: string;
  clause: string | null;
}

export interface PageResponse {
  doc_id: string;
  page: number;
  width: number;
  height: number;
  ocr_used: boolean;
  blocks: PageBlock[];
  chunk_ids: string[];
}

export interface HealthResponse {
  status: "ok" | "degraded";
  ready: boolean;
  service: string;
  environment: string;
  checks: Record<string, Record<string, unknown>>;
  warnings: string[];
}
