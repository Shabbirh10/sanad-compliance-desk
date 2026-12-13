"use client";

import { Loader2, Search, Sparkles } from "lucide-react";

import { directionForText } from "@/lib/format";

const EXAMPLES = [
  {
    label: "Encryption at rest",
    query: "Does the policy require encryption of personal data at rest?",
  },
  {
    label: "Breach window",
    query:
      "Within what time must NFG notify the competent supervisory authority of a notifiable personal data breach?",
  },
  {
    label: "مدة الاحتفاظ",
    query: "كم مدة الاحتفاظ بالبيانات الشخصية؟",
  },
  {
    label: "إبلاغ الاختراق",
    query: "ما هي المدة المحددة للإبلاغ عن personal data breach؟",
  },
];

interface QueryComposerProps {
  query: string;
  onQueryChange: (value: string) => void;
  onSubmit: () => void;
  loading: boolean;
  selectedCount: number;
  threadId: string | null;
  reuseThread: boolean;
  onReuseThreadChange: (value: boolean) => void;
  error: string | null;
}

export function QueryComposer({
  query,
  onQueryChange,
  onSubmit,
  loading,
  selectedCount,
  threadId,
  reuseThread,
  onReuseThreadChange,
  error,
}: QueryComposerProps) {
  const disabled = loading || query.trim().length < 2;

  return (
    <section className="paper-panel p-4 sm:p-5">
      <div className="flex items-center justify-between gap-3">
        <div>
          <p className="eyebrow">New review</p>
          <h2 className="mt-1 font-display text-2xl leading-tight text-ink">
            Ask a compliance question
          </h2>
        </div>
        <span className="chip border-ink/15 text-ink-soft">
          {selectedCount ? `${selectedCount} selected` : "Whole corpus"}
        </span>
      </div>

      <div className="relative mt-4">
        <Search className="pointer-events-none absolute start-4 top-4 h-4 w-4 text-ink-soft/60" />
        <textarea
          aria-label="Compliance question"
          value={query}
          onChange={(event) => onQueryChange(event.target.value)}
          onKeyDown={(event) => {
            if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
              event.preventDefault();
              if (!disabled) onSubmit();
            }
          }}
          dir={directionForText(query || "a")}
          rows={3}
          placeholder="Does the policy require encryption at rest? · كم مدة الاحتفاظ بالبيانات؟"
          className="field min-h-[104px] resize-y ps-11 leading-relaxed"
        />
        <span className="pointer-events-none absolute bottom-3 end-4 hidden items-center gap-1 font-mono text-[0.6rem] uppercase tracking-[0.12em] text-ink-soft/60 sm:flex">
          ⌘ + ↵
        </span>
      </div>

      <div className="mt-3 flex flex-wrap gap-1.5">
        {EXAMPLES.map((example) => (
          <button
            key={example.label}
            type="button"
            onClick={() => onQueryChange(example.query)}
            className="rounded-full border border-ink/12 bg-white/45 px-2.5 py-1 text-[0.68rem] text-ink-soft transition hover:border-teal/35 hover:bg-white hover:text-teal-deep"
          >
            {example.label}
          </button>
        ))}
      </div>

      {error ? (
        <p role="alert" className="mt-3 rounded-xl border border-rust/25 bg-rust/10 px-3 py-2 text-xs leading-relaxed text-rust">
          {error}
        </p>
      ) : null}

      <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-ink/10 pt-4">
        <div className="flex items-center gap-3">
          {threadId ? (
            <label className="flex cursor-pointer items-center gap-2 text-[0.7rem] text-ink-soft">
              <span
                className={`flex h-4 w-4 items-center justify-center rounded-[5px] border transition ${
                  reuseThread
                    ? "border-teal bg-teal text-white"
                    : "border-ink/25 bg-white/60 text-transparent"
                }`}
              >
                <Sparkles className="h-2.5 w-2.5" />
              </span>
              <input
                type="checkbox"
                checked={reuseThread}
                onChange={(event) => onReuseThreadChange(event.target.checked)}
                className="sr-only"
              />
              Continue thread{" "}
              <span className="font-mono text-[0.6rem] text-ink-soft/70">
                {threadId.slice(0, 12)}…
              </span>
            </label>
          ) : (
            <span className="text-[0.7rem] text-ink-soft">
              Each review starts a new thread.
            </span>
          )}
        </div>
        <button type="button" onClick={onSubmit} disabled={disabled} className="btn-primary">
          {loading ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <Sparkles className="h-4 w-4" />
          )}
          {loading ? "Reviewing evidence…" : "Run review"}
        </button>
      </div>
    </section>
  );
}
