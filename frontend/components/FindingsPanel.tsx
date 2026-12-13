"use client";

import {
  AlertTriangle,
  CheckCircle2,
  CornerDownLeft,
  Loader2,
  Quote,
  ShieldCheck,
  Sparkles,
  XCircle,
} from "lucide-react";

import { EvidenceChip, FindingBadge, LanguageTag, RiskChip, StatusBadge } from "./Badges";
import {
  citationKey,
  cx,
  directionForLanguage,
  findingMeta,
  percent,
  statusMeta,
  truncate,
} from "@/lib/format";
import type { Citation, ComplianceResponse, Finding } from "@/lib/types";

interface FindingsPanelProps {
  result: ComplianceResponse | null;
  loading: boolean;
  activeCitationKey: string | null;
  docNames: Record<string, string>;
  onCitation: (citation: Citation) => void;
}

function FindingIcon({ finding }: { finding: Finding }) {
  if (finding.status === "compliant") return <CheckCircle2 className="h-4 w-4" />;
  if (finding.status === "non_compliant") return <XCircle className="h-4 w-4" />;
  return <AlertTriangle className="h-4 w-4" />;
}

function LoadingPanel() {
  return (
    <section className="paper-panel p-6" role="status" aria-live="polite" aria-busy="true">
      <div className="flex items-center gap-3">
        <Loader2 className="h-5 w-5 animate-spin text-teal" />
        <div>
          <p className="eyebrow">Workflow running</p>
          <h2 className="mt-1 font-display text-2xl text-ink">Reading the policy</h2>
        </div>
      </div>
      <div className="mt-6 space-y-3">
        {[
          "Classifying language and planning checks",
          "Fusing dense + lexical retrieval, reranking",
          "Analysing findings and verifying every quote",
        ].map((step, index) => (
          <div
            key={step}
            className="flex items-center gap-3 rounded-2xl border border-ink/8 bg-white/35 px-4 py-3"
            style={{ animationDelay: `${index * 120}ms` }}
          >
            <span className="flex h-6 w-6 items-center justify-center rounded-full border border-teal/25 bg-teal/10 font-mono text-[0.65rem] text-teal-deep">
              {index + 1}
            </span>
            <span className="text-sm text-ink-soft">{step}</span>
            <span className="ms-auto h-1.5 w-16 overflow-hidden rounded-full bg-ink/10">
              <span className="block h-full w-1/2 animate-pulse rounded-full bg-teal/60" />
            </span>
          </div>
        ))}
      </div>
      <p className="mt-5 text-xs leading-relaxed text-ink-soft">
        The graph may run one refinement retrieval round if a citation cannot be grounded.
      </p>
    </section>
  );
}

function IntroPanel() {
  return (
    <section className="paper-panel relative overflow-hidden p-6 sm:p-7">
      <div className="absolute -end-12 -top-12 h-40 w-40 rounded-full border border-teal/15" />
      <div className="absolute -end-4 -top-4 h-24 w-24 rounded-full border border-teal/10" />
      <div className="relative">
        <div className="flex h-11 w-11 items-center justify-center rounded-full border border-teal/25 bg-teal/10 text-teal-deep">
          <ShieldCheck className="h-5 w-5" />
        </div>
        <p className="eyebrow mt-5">Grounded by construction</p>
        <h2 className="mt-1 max-w-md font-display text-3xl leading-tight text-ink">
          Every claim gets a receipt.
        </h2>
        <p className="mt-3 max-w-lg text-sm leading-relaxed text-ink-soft">
          Sanad plans checks in Arabic or English, retrieves with hybrid search, then
          validates each quotation against the exact chunk it cites. Unsupported assertions are
          downgraded to <span className="font-medium text-ink">unclear</span> — never dressed up
          as fact.
        </p>
        <ol className="mt-6 space-y-2.5">
          {[
            "Upload or select policies in the left rail.",
            "Ask one or more compliance questions.",
            "Click a citation to land on the highlighted clause.",
          ].map((step, index) => (
            <li key={step} className="flex items-start gap-3 text-sm text-ink-soft">
              <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-ink/5 font-mono text-[0.6rem] text-ink">
                {String(index + 1).padStart(2, "0")}
              </span>
              {step}
            </li>
          ))}
        </ol>
        <div className="mt-6 flex items-center gap-2 rounded-xl border border-ink/10 bg-white/35 px-3 py-2 text-[0.72rem] text-ink-soft">
          <Sparkles className="h-3.5 w-3.5 text-amber" />
          Works without API keys using the deterministic extractive fallback.
        </div>
      </div>
    </section>
  );
}

function CitationButton({
  citation,
  active,
  docNames,
  onCitation,
}: {
  citation: Citation;
  active: boolean;
  docNames: Record<string, string>;
  onCitation: (citation: Citation) => void;
}) {
  const name = citation.doc_filename || docNames[citation.doc_id] || "document";
  const location = citation.section || citation.clause || name;
  return (
    <button
      type="button"
      onClick={() => onCitation(citation)}
      className={cx(
        "group flex w-full items-start gap-2.5 rounded-xl border px-3 py-2.5 text-left transition",
        active
          ? "border-teal/35 bg-teal/10"
          : "border-ink/10 bg-white/45 hover:border-teal/25 hover:bg-white/75",
      )}
    >
      <Quote
        className={cx(
          "mt-0.5 h-3.5 w-3.5 shrink-0",
          active ? "text-teal-deep" : "text-ink-soft/55",
        )}
      />
      <span className="min-w-0 flex-1">
        <span className="flex flex-wrap items-center gap-x-2 gap-y-1 font-mono text-[0.6rem] uppercase tracking-[0.12em] text-ink-soft">
          <span>p.{citation.page}</span>
          <span className="text-ink/30">/</span>
          <span className="truncate normal-case tracking-normal">{location}</span>
        </span>
        <span
          dir={directionForLanguage(citation.language)}
          className="mt-1 block truncate text-[0.78rem] leading-relaxed text-ink"
        >
          {truncate(citation.quote, 150)}
        </span>
      </span>
      <CornerDownLeft
        className={cx(
          "mt-1 h-3 w-3 shrink-0 transition",
          active ? "text-teal" : "text-ink-soft/30 group-hover:text-teal/60",
        )}
      />
    </button>
  );
}

function FindingCard({
  finding,
  index,
  activeCitationKey,
  docNames,
  onCitation,
}: {
  finding: Finding;
  index: number;
  activeCitationKey: string | null;
  docNames: Record<string, string>;
  onCitation: (citation: Citation) => void;
}) {
  const meta = findingMeta[finding.status];
  const direction = directionForLanguage(finding.citations[0]?.language ?? "en");
  return (
    <article
      className="fade-up relative overflow-hidden rounded-2xl border border-ink/10 bg-white/45 p-4"
      style={{ animationDelay: `${index * 45}ms` }}
    >
      <span className={cx("absolute inset-y-0 start-0 w-1", meta.dot)} />
      <div className="flex flex-wrap items-start justify-between gap-2 ps-1.5">
        <div className="flex min-w-0 items-start gap-2.5">
          <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-ink/10 bg-white/70 font-mono text-[0.6rem] text-ink-soft">
            {String(index + 1).padStart(2, "0")}
          </span>
          <div className="min-w-0">
            <p className="eyebrow">Requirement</p>
            <h3
              dir={direction}
              className="mt-1 text-[0.9rem] font-medium leading-snug text-ink"
            >
              {finding.requirement}
            </h3>
          </div>
        </div>
        <FindingBadge status={finding.status} />
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-1.5 ps-1.5">
        <RiskChip risk={finding.risk_level} />
        <EvidenceChip status={finding.evidence_status} />
        <span className="chip border-ink/12 text-ink-soft">
          {percent(finding.confidence)} confidence
        </span>
      </div>

      <p
        dir={direction}
        className="mt-3 ps-1.5 text-[0.83rem] leading-relaxed text-ink-soft"
      >
        {finding.rationale}
      </p>

      {finding.remediation ? (
        <p className="mt-2 rounded-lg border border-amber/20 bg-amber/10 px-3 py-2 text-[0.76rem] leading-relaxed text-amber">
          {finding.remediation}
        </p>
      ) : null}

      <div className="mt-3 space-y-1.5 ps-1.5">
        {finding.citations.length ? (
          finding.citations.map((citation) => (
            <CitationButton
              key={citationKey(citation)}
              citation={citation}
              active={activeCitationKey === citationKey(citation)}
              docNames={docNames}
              onCitation={onCitation}
            />
          ))
        ) : (
          <p className="rounded-xl border border-dashed border-ink/15 px-3 py-2.5 text-[0.76rem] text-ink-soft">
            No verified quote supports this finding, so it is held as unclear.
          </p>
        )}
      </div>
    </article>
  );
}

export function FindingsPanel({
  result,
  loading,
  activeCitationKey,
  docNames,
  onCitation,
}: FindingsPanelProps) {
  if (loading) return <LoadingPanel />;
  if (!result) return <IntroPanel />;

  const meta = statusMeta[result.status];
  const direction = directionForLanguage(result.language);
  const support = result.grounding.support_ratio;

  return (
    <section className="paper-panel overflow-hidden">
      <div className="border-b border-ink/10 p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="eyebrow">Review result</p>
            <h2 className="mt-1 font-display text-3xl leading-tight text-ink">
              {result.status === "verified" ? "Grounded review" : "Evidence-limited review"}
            </h2>
            <p className="mt-2 max-w-xl text-sm leading-relaxed text-ink-soft">
              {meta.description}
            </p>
          </div>
          <div className="flex flex-col items-end gap-1.5">
            <StatusBadge status={result.status} />
            <LanguageTag language={result.language} />
          </div>
        </div>

        <p
          dir={direction}
          className="mt-4 rounded-2xl border border-ink/8 bg-white/45 px-4 py-3 text-[0.86rem] leading-relaxed text-ink"
        >
          {result.summary}
        </p>

        <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
          {[
            { label: "Findings", value: String(result.findings.length) },
            { label: "Citations", value: String(result.citations.length) },
            { label: "Quote support", value: percent(support) },
            { label: "Latency", value: `${result.latency_ms} ms` },
          ].map((stat) => (
            <div
              key={stat.label}
              className="rounded-xl border border-ink/8 bg-white/35 px-3 py-2"
            >
              <p className="font-mono text-[0.56rem] uppercase tracking-[0.14em] text-ink-soft">
                {stat.label}
              </p>
              <p className="mt-0.5 font-display text-lg leading-none text-ink">{stat.value}</p>
            </div>
          ))}
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-2 font-mono text-[0.58rem] uppercase tracking-[0.12em] text-ink-soft">
          <span>eval {result.evaluation_id.slice(0, 8)}</span>
          <span className="text-ink/25">/</span>
          <span>{result.model}</span>
          <span className="text-ink/25">/</span>
          <span>
            {result.grounding.iterations === 0
              ? "no refinement loop"
              : `${result.grounding.iterations} refinement pass${result.grounding.iterations === 1 ? "" : "es"}`}
          </span>
          {result.grounding.refined ? (
            <span className="chip border-amber/25 bg-amber/10 text-amber">refined</span>
          ) : null}
        </div>
      </div>

      <div className="p-3 sm:p-4">
        <div className="mb-2 flex items-center justify-between px-1">
          <p className="eyebrow">Findings</p>
          <p className="font-mono text-[0.58rem] uppercase tracking-[0.12em] text-ink-soft">
            {result.grounding.supported_citations}/{result.grounding.checked_citations} quotes
            verified
          </p>
        </div>
        {result.findings.length ? (
          <div className="space-y-2.5">
            {result.findings.map((finding, index) => (
              <FindingCard
                key={finding.id}
                finding={finding}
                index={index}
                activeCitationKey={activeCitationKey}
                docNames={docNames}
                onCitation={onCitation}
              />
            ))}
          </div>
        ) : (
          <p className="rounded-2xl border border-dashed border-ink/15 px-4 py-6 text-center text-sm text-ink-soft">
            No findings were produced. Try a more specific question or add a policy document.
          </p>
        )}

        <p className="mt-3 px-1 text-[0.68rem] leading-relaxed text-ink-soft/80">
          Grounding check: {result.grounding.notes || "Quotes were validated against retrieved chunks."}
        </p>
      </div>
    </section>
  );
}
