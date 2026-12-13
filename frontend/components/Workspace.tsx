"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Globe2, Info, ShieldCheck, WifiOff } from "lucide-react";

import { DocumentRail } from "./DocumentRail";
import { FindingsPanel } from "./FindingsPanel";
import { PagePreview } from "./PagePreview";
import { QueryComposer } from "./QueryComposer";
import {
  ApiError,
  evaluateCompliance,
  getHealth,
  getPage,
  ingestDocument,
  listDocuments,
} from "@/lib/api";
import { citationKey, cx } from "@/lib/format";
import type {
  Citation,
  ComplianceResponse,
  DocumentSummary,
  HealthResponse,
  PageResponse,
} from "@/lib/types";

function isAbort(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

function messageFor(error: unknown): string {
  if (error instanceof ApiError) {
    return error.status === 0
      ? "The backend could not be reached."
      : `${error.detail}`;
  }
  if (error instanceof TypeError) {
    return "The backend could not be reached. Check that it is running and CORS allows this origin.";
  }
  if (error instanceof Error) return error.message;
  return "Something went wrong.";
}

export function Workspace() {
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [loadingDocs, setLoadingDocs] = useState(true);
  const [docsError, setDocsError] = useState<string | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);

  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [query, setQuery] = useState("");
  const [evaluating, setEvaluating] = useState(false);
  const [evalError, setEvalError] = useState<string | null>(null);
  const [result, setResult] = useState<ComplianceResponse | null>(null);
  const [reuseThread, setReuseThread] = useState(false);

  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploadNote, setUploadNote] = useState<string | null>(null);

  const [activeKey, setActiveKey] = useState<string | null>(null);
  const [previewDocId, setPreviewDocId] = useState<string | null>(null);
  const [previewPage, setPreviewPage] = useState(1);
  const [pageData, setPageData] = useState<PageResponse | null>(null);
  const [pageLoading, setPageLoading] = useState(false);
  const [pageError, setPageError] = useState<string | null>(null);
  const evaluateAbort = useRef<AbortController | null>(null);
  const sourcePreviewRef = useRef<HTMLDivElement | null>(null);

  const loadDocuments = useCallback(async (signal?: AbortSignal) => {
    setLoadingDocs(true);
    try {
      const payload = await listDocuments(signal);
      setDocuments(payload.items);
      setDocsError(null);
    } catch (error) {
      if (isAbort(error)) return;
      setDocsError(messageFor(error));
    } finally {
      setLoadingDocs(false);
    }
  }, []);

  const loadHealth = useCallback(async (signal?: AbortSignal) => {
    try {
      const payload = await getHealth(signal);
      setHealth(payload);
      setHealthError(null);
    } catch (error) {
      if (isAbort(error)) return;
      setHealthError(messageFor(error));
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadDocuments(controller.signal);
    void loadHealth(controller.signal);
    return () => controller.abort();
  }, [loadDocuments, loadHealth]);

  useEffect(() => {
    if (!previewDocId) return;
    const controller = new AbortController();
    setPageLoading(true);
    setPageError(null);
    setPageData(null);
    getPage(previewDocId, previewPage, controller.signal)
      .then((payload) => setPageData(payload))
      .catch((error) => {
        if (!isAbort(error)) setPageError(messageFor(error));
      })
      .finally(() => setPageLoading(false));
    return () => controller.abort();
  }, [previewDocId, previewPage]);

  const docNames = useMemo(() => {
    const map: Record<string, string> = {};
    for (const document of documents) map[document.id] = document.filename;
    return map;
  }, [documents]);

  const previewDocument = useMemo(
    () => documents.find((document) => document.id === previewDocId) ?? null,
    [documents, previewDocId],
  );

  const activeCitation = useMemo(() => {
    if (!result || !activeKey) return null;
    return result.citations.find((citation) => citationKey(citation) === activeKey) ?? null;
  }, [result, activeKey]);

  const toggleDocument = (id: string) => {
    setSelectedIds((previous) => {
      const next = new Set(previous);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const selectCitation = useCallback((citation: Citation) => {
    setActiveKey(citationKey(citation));
    setPreviewDocId(citation.doc_id);
    setPreviewPage(citation.page);
  }, []);

  const previewFromRail = (document: DocumentSummary) => {
    setPreviewDocId(document.id);
    setPreviewPage(1);
    requestAnimationFrame(() => {
      sourcePreviewRef.current?.scrollIntoView({
        behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth",
        block: "start",
      });
    });
  };

  const handleUpload = async (file: File) => {
    setUploading(true);
    setUploadError(null);
    setUploadNote(null);
    try {
      const payload = await ingestDocument(file);
      await loadDocuments();
      setSelectedIds((previous) => new Set(previous).add(payload.document.id));
      setUploadNote(
        payload.deduplicated
          ? `“${payload.document.filename}” was already indexed. Reused the existing document.`
          : `Indexed “${payload.document.filename}” — ${payload.document.chunk_count} chunks, ${payload.document.page_count} page(s).`,
      );
      void loadHealth();
    } catch (error) {
      setUploadError(messageFor(error));
    } finally {
      setUploading(false);
    }
  };

  const handleSubmit = async () => {
    const trimmed = query.trim();
    if (trimmed.length < 2 || evaluating) return;
    evaluateAbort.current?.abort();
    const controller = new AbortController();
    evaluateAbort.current = controller;
    setEvaluating(true);
    setEvalError(null);
    try {
      const payload = await evaluateCompliance(
        {
          query: trimmed,
          docIds: [...selectedIds],
          threadId: reuseThread ? result?.thread_id ?? null : null,
        },
        controller.signal,
      );
      setResult(payload);
      setReuseThread(false);
      const first =
        payload.citations[0] ??
        payload.findings.flatMap((finding) => finding.citations)[0] ??
        null;
      if (first) {
        selectCitation(first);
      } else if (selectedIds.size) {
        const [firstDoc] = [...selectedIds];
        setPreviewDocId(firstDoc);
        setPreviewPage(1);
      }
      void loadHealth();
    } catch (error) {
      if (isAbort(error)) return;
      setEvalError(messageFor(error));
    } finally {
      setEvaluating(false);
    }
  };

  const handleRefresh = () => {
    void loadDocuments();
    void loadHealth();
  };

  const selectedCount = selectedIds.size;
  const backendDown = Boolean(healthError) || (health !== null && !health.ready);
  const warnings = health?.warnings ?? [];

  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-30 border-b border-ink/10 bg-paper/80 backdrop-blur-xl">
        <div className="mx-auto flex max-w-[1680px] items-center gap-3 px-4 py-3 lg:px-8">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-ink text-paper shadow-sm">
              <ShieldCheck className="h-4.5 w-4.5" />
            </div>
            <div>
              <p className="font-display text-lg leading-none text-ink">
                Sanad{" "}
                <span dir="rtl" className="text-teal-deep">
                  سند
                </span>
              </p>
              <p className="mt-0.5 font-mono text-[0.55rem] uppercase tracking-[0.2em] text-ink-soft">
                Bilingual compliance desk
              </p>
            </div>
          </div>

          <div className="ms-auto flex items-center gap-2">
            {warnings.length ? (
              <span
                className="hidden items-center gap-1 rounded-full border border-amber/25 bg-amber/10 px-2.5 py-1 font-mono text-[0.55rem] uppercase tracking-[0.12em] text-amber sm:flex"
                title={warnings.join(" · ")}
              >
                <Info className="h-3 w-3" />
                fallback active
              </span>
            ) : null}
            <span
              className={cx(
                "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 font-mono text-[0.58rem] uppercase tracking-[0.12em]",
                backendDown
                  ? "border-rust/25 bg-rust/10 text-rust"
                  : "border-teal/25 bg-teal/10 text-teal-deep",
              )}
              title={healthError ?? health?.checks?.database ? "Backend health" : undefined}
            >
              <span
                className={cx(
                  "h-1.5 w-1.5 rounded-full",
                  backendDown ? "bg-rust" : "bg-teal pulse-dot",
                )}
              />
              {healthError ? "offline" : health ? health.status : "connecting"}
            </span>
            <span className="hidden items-center gap-1.5 rounded-full border border-ink/12 px-2.5 py-1 font-mono text-[0.58rem] uppercase tracking-[0.12em] text-ink-soft md:inline-flex">
              <Globe2 className="h-3 w-3" />
              ar / en
            </span>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-[1680px] px-4 pb-12 lg:px-8">
        <section className="flex flex-wrap items-end justify-between gap-4 pb-5 pt-7">
          <div>
            <p className="eyebrow">Arabic / English · evidence first</p>
            <h1 className="mt-2 max-w-3xl font-display text-[2.15rem] leading-[1.05] text-ink sm:text-5xl">
              Read the clause.
              <br className="hidden sm:block" /> Then trust the answer.
            </h1>
          </div>
          <p className="max-w-sm text-sm leading-relaxed text-ink-soft">
            Hybrid retrieval, cross-encoder reranking, and a verification pass that refuses to
            cite anything it cannot quote.
          </p>
        </section>

        {backendDown ? (
          <div className="mb-4 flex items-start gap-2.5 rounded-2xl border border-rust/25 bg-rust/10 px-4 py-3 text-sm text-rust">
            <WifiOff className="mt-0.5 h-4 w-4 shrink-0" />
            <div>
              <p className="font-medium">Backend unavailable</p>
              <p className="mt-0.5 text-xs leading-relaxed text-rust/85">
                {healthError ||
                  "The API reports a degraded state. Start the FastAPI service and refresh."}
              </p>
            </div>
          </div>
        ) : null}

        {docsError && !backendDown ? (
          <div className="mb-4 rounded-2xl border border-amber/25 bg-amber/10 px-4 py-3 text-sm text-amber">
            {docsError}
          </div>
        ) : null}

        <div className="grid items-stretch gap-4 xl:grid-cols-[286px_minmax(0,1.04fr)_minmax(0,0.96fr)]">
          <DocumentRail
            documents={documents}
            selectedIds={selectedIds}
            loading={loadingDocs}
            uploading={uploading}
            uploadError={uploadError}
            uploadNote={uploadNote}
            onToggle={toggleDocument}
            onSelectAll={() => setSelectedIds(new Set(documents.map((document) => document.id)))}
            onClearSelection={() => setSelectedIds(new Set())}
            onPreview={previewFromRail}
            onRefresh={handleRefresh}
            onUpload={handleUpload}
            onDismissUploadNote={() => setUploadNote(null)}
          />

          <div className="min-w-0 space-y-4">
            <QueryComposer
              query={query}
              onQueryChange={setQuery}
              onSubmit={handleSubmit}
              loading={evaluating}
              selectedCount={selectedCount}
              threadId={result?.thread_id ?? null}
              reuseThread={reuseThread}
              onReuseThreadChange={setReuseThread}
              error={evalError}
            />
            <FindingsPanel
              result={result}
              loading={evaluating}
              activeCitationKey={activeKey}
              docNames={docNames}
              onCitation={selectCitation}
            />
          </div>

          <div ref={sourcePreviewRef} className="scroll-mt-20">
            <PagePreview
              document={previewDocument}
              page={previewPage}
              pageData={pageData}
              loading={pageLoading}
              error={pageError}
              citations={result?.citations ?? []}
              activeCitationKey={activeKey}
              activeCitation={activeCitation}
              onCitation={selectCitation}
              onPageChange={(next) =>
                setPreviewPage(Math.max(1, Math.min(previewDocument?.page_count || 1, next)))
              }
            />
          </div>
        </div>

        <footer className="mt-8 flex flex-wrap items-center justify-between gap-3 border-t border-ink/10 pt-4 font-mono text-[0.58rem] uppercase tracking-[0.14em] text-ink-soft/70">
          <span>hybrid retrieval · rrf · cross-encoder · review checkpoints</span>
          <span>no citation without a verified quote</span>
        </footer>
      </main>
    </div>
  );
}
