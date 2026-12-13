"use client";

import { useEffect, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  FileSearch,
  Loader2,
  ScanLine,
} from "lucide-react";

import { documentPreviewUrl, pageImageUrl, sourceFileUrl } from "@/lib/api";
import {
  citationKey,
  cx,
  directionForLanguage,
  truncate,
} from "@/lib/format";
import type { Citation, DocumentSummary, PageResponse } from "@/lib/types";

interface PagePreviewProps {
  document: DocumentSummary | null;
  page: number;
  pageData: PageResponse | null;
  loading: boolean;
  error: string | null;
  citations: Citation[];
  activeCitationKey: string | null;
  activeCitation: Citation | null;
  onCitation: (citation: Citation) => void;
  onPageChange: (page: number) => void;
}

function EmptyCanvas() {
  return (
    <div className="paper-panel flex min-h-[420px] flex-col items-center justify-center p-8 text-center xl:sticky xl:top-6 xl:h-full">
      <div className="flex h-14 w-14 items-center justify-center rounded-full border border-dashed border-ink/20 text-ink-soft/60">
        <FileSearch className="h-6 w-6" />
      </div>
      <p className="mt-4 font-display text-2xl text-ink">Citation canvas</p>
      <p className="mt-2 max-w-xs text-sm leading-relaxed text-ink-soft">
        Run a review, then select a finding quote. The exact page and bounding box will appear
        here.
      </p>
      <div className="mt-5 flex items-center gap-2 font-mono text-[0.6rem] uppercase tracking-[0.16em] text-ink-soft/60">
        <ScanLine className="h-3.5 w-3.5" />
        page · clause · bbox
      </div>
    </div>
  );
}

export function PagePreview({
  document,
  page,
  pageData,
  loading,
  error,
  citations,
  activeCitationKey,
  activeCitation,
  onCitation,
  onPageChange,
}: PagePreviewProps) {
  const [imageFailed, setImageFailed] = useState(false);

  useEffect(() => {
    setImageFailed(false);
  }, [document?.id, page]);

  if (!document) return <EmptyCanvas />;

  const isPdf =
    document.content_type === "application/pdf" ||
    document.filename.toLowerCase().endsWith(".pdf");
  const isDocx = document.filename.toLowerCase().endsWith(".docx");
  const width = pageData?.width && pageData.width > 0 ? pageData.width : 612;
  const height = pageData?.height && pageData.height > 0 ? pageData.height : 792;
  const pageCount = Math.max(document.page_count, 1);
  const pageCitations = citations.filter(
    (citation) => citation.doc_id === document.id && citation.page === page,
  );
  const showFallback = !isPdf || imageFailed || (!!pageData && pageData.width === 0);

  return (
    <aside className="paper-panel overflow-hidden xl:sticky xl:top-6">
      <div className="flex items-center justify-between gap-3 border-b border-ink/10 px-4 py-3">
        <div className="min-w-0">
          <p className="eyebrow">Source preview</p>
          <p className="mt-0.5 truncate text-sm font-medium text-ink" title={document.filename}>
            {document.filename}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <button
            type="button"
            onClick={() => onPageChange(page - 1)}
            disabled={page <= 1 || loading}
            className="rounded-full border border-ink/10 p-1.5 text-ink-soft transition hover:border-ink/25 hover:text-ink disabled:opacity-30"
            aria-label="Previous page"
          >
            <ChevronLeft className="h-3.5 w-3.5" />
          </button>
          <span className="min-w-[3.8rem] text-center font-mono text-[0.62rem] uppercase tracking-[0.1em] text-ink-soft">
            {page} / {pageCount}
          </span>
          <button
            type="button"
            onClick={() => onPageChange(page + 1)}
            disabled={page >= pageCount || loading}
            className="rounded-full border border-ink/10 p-1.5 text-ink-soft transition hover:border-ink/25 hover:text-ink disabled:opacity-30"
            aria-label="Next page"
          >
            <ChevronRight className="h-3.5 w-3.5" />
          </button>
          <a
            href={sourceFileUrl(document.id)}
            target="_blank"
            rel="noreferrer"
            className="ms-1 rounded-full border border-ink/10 p-1.5 text-ink-soft transition hover:border-teal/30 hover:text-teal"
            aria-label="Open source file"
          >
            <ExternalLink className="h-3.5 w-3.5" />
          </a>
        </div>
      </div>

      <div className="max-h-[calc(100vh-11rem)] overflow-y-auto p-3">
        {loading ? (
          <div className="flex min-h-[360px] items-center justify-center rounded-xl border border-ink/10 bg-white/35">
            <div className="text-center">
              <Loader2 className="mx-auto h-5 w-5 animate-spin text-teal" />
              <p className="mt-2 font-mono text-[0.6rem] uppercase tracking-[0.12em] text-ink-soft">
                Rendering page
              </p>
            </div>
          </div>
        ) : error ? (
          <div className="flex min-h-[300px] items-center justify-center rounded-xl border border-rust/20 bg-rust/5 px-6 text-center">
            <p className="text-sm leading-relaxed text-rust">{error}</p>
          </div>
        ) : isDocx ? (
          <iframe
            key={document.id}
            src={documentPreviewUrl(document.id)}
            title={`Document preview: ${document.filename}`}
            className="h-[calc(100vh-15rem)] min-h-[520px] w-full rounded-xl border border-ink/10 bg-white"
          />
        ) : showFallback ? (
          <div className="rounded-xl border border-ink/10 bg-white/55 p-4">
            <div className="flex items-center gap-2 border-b border-ink/10 pb-2">
              <ScanLine className="h-3.5 w-3.5 text-teal" />
              <p className="font-mono text-[0.6rem] uppercase tracking-[0.12em] text-ink-soft">
                Extracted page text
              </p>
            </div>
            <div className="mt-3 space-y-2">
              {pageData?.blocks.length ? (
                pageData.blocks.map((block, index) => {
                  const active =
                    activeCitation &&
                    (block.text.includes(activeCitation.quote) ||
                      activeCitation.quote.includes(block.text));
                  return (
                    <p
                      key={`${index}-${block.text.slice(0, 16)}`}
                      dir={directionForLanguage(document.language)}
                      className={cx(
                        "rounded-lg px-2.5 py-2 text-[0.82rem] leading-relaxed",
                        block.kind === "heading"
                          ? "font-display text-base text-ink"
                          : "text-ink-soft",
                        active
                          ? "border border-teal/30 bg-teal/10 text-ink"
                          : "border border-transparent",
                      )}
                    >
                      {block.text}
                    </p>
                  );
                })
              ) : (
                <p className="py-8 text-center text-sm text-ink-soft">
                  No page text is available for this source.
                </p>
              )}
            </div>
          </div>
        ) : (
          <div
            className="relative mx-auto w-full overflow-hidden rounded-lg border border-ink/15 bg-white shadow-sm"
            style={{ aspectRatio: `${width} / ${height}` }}
          >
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={pageImageUrl(document.id, page)}
              alt={`${document.filename} page ${page}`}
              className="absolute inset-0 h-full w-full object-contain"
              onError={() => setImageFailed(true)}
            />
            <div className="absolute inset-0">
              {pageCitations.map((citation) => {
                const bbox = citation.bbox;
                if (!bbox || bbox.length < 4) return null;
                const [x0, y0, x1, y1] = bbox.map((value) => Number(value));
                const left = Math.max(0, Math.min(100, (x0 / width) * 100));
                const top = Math.max(0, Math.min(100, (y0 / height) * 100));
                const boxWidth = Math.max(0.4, Math.min(100 - left, ((x1 - x0) / width) * 100));
                const boxHeight = Math.max(0.4, Math.min(100 - top, ((y1 - y0) / height) * 100));
                const active = citationKey(citation) === activeCitationKey;
                return (
                  <button
                    key={citationKey(citation)}
                    type="button"
                    onClick={() => onCitation(citation)}
                    aria-label={`Citation on page ${citation.page}`}
                    className={cx("citation-box", active && "citation-box-active")}
                    style={{
                      left: `${left}%`,
                      top: `${top}%`,
                      width: `${boxWidth}%`,
                      height: `${boxHeight}%`,
                    }}
                  />
                );
              })}
            </div>
            {pageData?.ocr_used ? (
              <span className="absolute bottom-2 end-2 rounded-full bg-ink/75 px-2 py-0.5 font-mono text-[0.55rem] uppercase tracking-[0.12em] text-white">
                OCR text layer
              </span>
            ) : null}
          </div>
        )}

        {activeCitation ? (
          <div className="mt-3 rounded-xl border border-teal/20 bg-teal/8 px-3 py-2.5">
            <div className="flex flex-wrap items-center gap-2 font-mono text-[0.58rem] uppercase tracking-[0.12em] text-teal-deep">
              <span>p.{activeCitation.page}</span>
              {activeCitation.section ? (
                <>
                  <span className="text-teal/40">/</span>
                  <span className="normal-case tracking-normal">{activeCitation.section}</span>
                </>
              ) : null}
              {activeCitation.bbox ? <span className="text-teal/50">bbox anchored</span> : null}
            </div>
            <p
              dir={directionForLanguage(activeCitation.language)}
              className="mt-1.5 text-[0.78rem] leading-relaxed text-ink"
            >
              {truncate(activeCitation.quote, 320)}
            </p>
          </div>
        ) : null}

        {pageCitations.length > 1 ? (
          <div className="mt-2 flex flex-wrap gap-1.5">
            {pageCitations.map((citation, index) => (
              <button
                key={citationKey(citation)}
                type="button"
                onClick={() => onCitation(citation)}
                className={cx(
                  "rounded-full border px-2.5 py-1 font-mono text-[0.58rem] uppercase tracking-[0.1em] transition",
                  citationKey(citation) === activeCitationKey
                    ? "border-teal/35 bg-teal/10 text-teal-deep"
                    : "border-ink/12 bg-white/45 text-ink-soft hover:border-teal/25",
                )}
              >
                quote {String(index + 1).padStart(2, "0")}
              </button>
            ))}
          </div>
        ) : null}
      </div>
    </aside>
  );
}
