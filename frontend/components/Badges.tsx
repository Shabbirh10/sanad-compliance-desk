import {
  evidenceMeta,
  findingMeta,
  languageLabel,
  riskMeta,
  statusMeta,
} from "@/lib/format";
import type {
  EvaluationStatus,
  EvidenceStatus,
  FindingStatus,
  Language,
  RiskLevel,
} from "@/lib/types";

export function StatusBadge({ status }: { status: EvaluationStatus }) {
  const meta = statusMeta[status];
  return (
    <span className={`chip ${meta.tone}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${meta.dot}`} />
      {meta.label}
    </span>
  );
}

export function FindingBadge({ status }: { status: FindingStatus }) {
  const meta = findingMeta[status];
  return (
    <span className={`chip ${meta.tone}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${meta.dot}`} />
      {meta.label}
    </span>
  );
}

export function RiskChip({ risk }: { risk: RiskLevel }) {
  const meta = riskMeta[risk];
  return <span className={`chip ${meta.className}`}>{meta.label}</span>;
}

export function EvidenceChip({ status }: { status: EvidenceStatus }) {
  const meta = evidenceMeta[status];
  return <span className={`chip ${meta.className}`}>{meta.label}</span>;
}

export function LanguageTag({ language }: { language: Language }) {
  return (
    <span className="chip border-ink/15 text-ink-soft">
      <span className="font-display text-[0.78rem] normal-case tracking-normal">
        {languageLabel[language]}
      </span>
    </span>
  );
}
