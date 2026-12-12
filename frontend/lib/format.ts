import type {
  Citation,
  EvaluationStatus,
  EvidenceStatus,
  FindingStatus,
  Language,
  RiskLevel,
} from "./types";

export function cx(...values: Array<string | false | null | undefined>): string {
  return values.filter(Boolean).join(" ");
}

export function directionForText(text: string): "rtl" | "ltr" {
  const arabic = (text.match(/[\u0621-\u064a]/g) ?? []).length;
  const latin = (text.match(/[A-Za-z]/g) ?? []).length;
  return arabic > latin ? "rtl" : "ltr";
}

export function directionForLanguage(language: Language | undefined | null): "rtl" | "ltr" {
  return language === "ar" || language === "mixed" ? "rtl" : "ltr";
}

export function citationKey(citation: Citation): string {
  return `${citation.chunk_id}:${citation.page}:${citation.quote.slice(0, 48)}`;
}

export function truncate(value: string, limit = 160): string {
  if (value.length <= limit) return value;
  return `${value.slice(0, limit - 1).trimEnd()}…`;
}

export function formatDate(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat("en", {
    month: "short",
    day: "2-digit",
    year: "numeric",
  }).format(date);
}

export function percent(value: number): string {
  return `${Math.round(Math.max(0, Math.min(1, value)) * 100)}%`;
}

export const statusMeta: Record<
  EvaluationStatus,
  { label: string; tone: string; dot: string; description: string }
> = {
  verified: {
    label: "Verified",
    tone: "border-teal/25 bg-teal/10 text-teal-deep",
    dot: "bg-teal",
    description: "Every finding is backed by a verified quote.",
  },
  insufficient_evidence: {
    label: "Evidence shortfall",
    tone: "border-amber/30 bg-amber/10 text-amber",
    dot: "bg-amber",
    description: "At least one requirement remains unclear or only partly grounded.",
  },
  no_findings: {
    label: "No findings",
    tone: "border-ink/15 bg-ink/5 text-ink-soft",
    dot: "bg-ink/40",
    description: "The workflow produced no assessable requirement.",
  },
};

export const findingMeta: Record<
  FindingStatus,
  { label: string; tone: string; dot: string }
> = {
  compliant: {
    label: "Compliant",
    tone: "border-teal/25 bg-teal/10 text-teal-deep",
    dot: "bg-teal",
  },
  non_compliant: {
    label: "Non-compliant",
    tone: "border-rust/30 bg-rust/10 text-rust",
    dot: "bg-rust",
  },
  unclear: {
    label: "Unclear",
    tone: "border-amber/30 bg-amber/10 text-amber",
    dot: "bg-amber",
  },
};

export const riskMeta: Record<RiskLevel, { label: string; className: string }> = {
  low: { label: "Low risk", className: "text-ink-soft border-ink/15" },
  medium: { label: "Medium risk", className: "text-amber border-amber/30" },
  high: { label: "High risk", className: "text-rust border-rust/30" },
  critical: { label: "Critical", className: "text-white border-rust bg-rust" },
};

export const evidenceMeta: Record<EvidenceStatus, { label: string; className: string }> = {
  sufficient: { label: "Grounded", className: "text-teal-deep border-teal/25" },
  partial: { label: "Partly grounded", className: "text-amber border-amber/30" },
  insufficient_evidence: {
    label: "No support",
    className: "text-rust border-rust/30",
  },
};

export const languageLabel: Record<Language, string> = {
  ar: "العربية",
  en: "English",
  mixed: "Mixed",
};
