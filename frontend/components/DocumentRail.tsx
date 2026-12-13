"use client";

import { useRef, useState } from "react";
import {
  Check,
  Eye,
  FileText,
  Loader2,
  RefreshCw,
  Search,
  Upload,
  X,
} from "lucide-react";

import { languageLabel } from "@/lib/format";
import type { DocumentSummary } from "@/lib/types";

interface DocumentRailProps {
  documents: DocumentSummary[];
  selectedIds: Set<string>;
  loading: boolean;
  uploading: boolean;
  uploadError: string | null;
  uploadNote: string | null;
  onToggle: (id: string) => void;
  onSelectAll: () => void;
  onClearSelection: () => void;
  onPreview: (document: DocumentSummary) => void;
  onRefresh: () => void;
  onUpload: (file: File) => void;
  onDismissUploadNote: () => void;
}

export function DocumentRail({
  documents,
  selectedIds,
  loading,
  uploading,
  uploadError,
  uploadNote,
  onToggle,
  onSelectAll,
  onClearSelection,
  onPreview,
  onRefresh,
  onUpload,
  onDismissUploadNote,
}: DocumentRailProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [dragging, setDragging] = useState(false);
  const [filter, setFilter] = useState("");
  const totalChunks = documents.reduce((sum, document) => sum + document.chunk_count, 0);
  const allDocumentsSelected =
    documents.length > 0 && documents.every((document) => selectedIds.has(document.id));
  const visibleDocuments = documents.filter((document) =>
    document.filename.toLocaleLowerCase().includes(filter.trim().toLocaleLowerCase()),
  );

  const chooseFile = (file: File | undefined) => {
    if (file) onUpload(file);
    if (inputRef.current) inputRef.current.value = "";
  };

  return (
    <aside className="paper-panel flex min-h-[420px] flex-col overflow-hidden xl:sticky xl:top-6 xl:max-h-[calc(100vh-3rem)]">
      <div className="border-b border-ink/10 px-4 py-4">
        <div className="flex items-center justify-between">
          <p className="eyebrow">Evidence corpus</p>
          <button
            type="button"
            onClick={onRefresh}
            disabled={loading}
            className="rounded-full p-1.5 text-ink-soft transition hover:bg-ink/5 hover:text-ink disabled:opacity-40"
            aria-label="Refresh documents"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          </button>
        </div>
        <div className="mt-3 flex items-end gap-2">
          <span className="font-display text-3xl leading-none text-ink">{documents.length}</span>
          <span className="pb-0.5 text-xs text-ink-soft">
            documents · {totalChunks} chunks
          </span>
        </div>
        <p className="mt-2 text-xs leading-relaxed text-ink-soft">
          {selectedIds.size === 0
            ? "Searching all documents. Select policies to narrow the review."
            : `Reviewing ${selectedIds.size} selected ${selectedIds.size === 1 ? "document" : "documents"}.`}
        </p>
        {documents.length > 0 ? (
          <div className="mt-3 flex items-center justify-between gap-2">
            <span className="font-mono text-[0.62rem] uppercase tracking-[0.1em] text-ink-soft">
              Document scope
            </span>
            {allDocumentsSelected ? (
              <button
                type="button"
                onClick={onClearSelection}
                className="text-xs font-medium text-teal-deep hover:underline"
              >
                Search all
              </button>
            ) : (
              <button
                type="button"
                onClick={onSelectAll}
                className="text-xs font-medium text-teal-deep hover:underline"
              >
                Select all
              </button>
            )}
          </div>
        ) : null}
        {documents.length > 0 ? (
          <label className="relative mt-3 block">
            <Search className="pointer-events-none absolute start-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-soft/60" />
            <input
              type="search"
              value={filter}
              onChange={(event) => setFilter(event.target.value)}
              placeholder="Find a document"
              aria-label="Find a document in the evidence corpus"
              className="w-full rounded-xl border border-ink/12 bg-white/55 py-2 ps-9 pe-3 text-xs text-ink placeholder:text-ink-soft/55 focus:border-teal/45 focus:bg-white focus:outline-none"
            />
          </label>
        ) : null}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-2 py-2">
        {loading && documents.length === 0 ? (
          <div className="space-y-2 px-2 py-3">
            {[0, 1, 2].map((item) => (
              <div key={item} className="animate-pulse rounded-2xl bg-ink/5 p-4">
                <div className="h-2.5 w-2/3 rounded bg-ink/10" />
                <div className="mt-2 h-2 w-1/3 rounded bg-ink/10" />
              </div>
            ))}
          </div>
        ) : documents.length === 0 ? (
          <div className="px-3 py-8 text-center">
            <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-full border border-dashed border-ink/20 text-ink-soft">
              <FileText className="h-5 w-5" />
            </div>
            <p className="mt-3 font-display text-lg text-ink">Empty shelf</p>
            <p className="mt-1 text-xs leading-relaxed text-ink-soft">
              Upload a policy PDF, DOCX, or text file to begin.
            </p>
          </div>
        ) : (
          visibleDocuments.length ? <ul className="space-y-1">
            {visibleDocuments.map((document) => {
              const selected = selectedIds.has(document.id);
              return (
                <li key={document.id}>
                  <div className={`doc-row ${selected ? "doc-row-active" : ""}`}>
                    <button
                      type="button"
                      onClick={() => onToggle(document.id)}
                      aria-pressed={selected}
                      className="flex min-w-0 flex-1 items-start gap-3 text-left"
                    >
                      <span
                        className={`mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-[5px] border transition ${
                          selected
                            ? "border-teal bg-teal text-white"
                            : "border-ink/25 bg-white/60 text-transparent"
                        }`}
                      >
                        <Check className="h-3 w-3" strokeWidth={3} />
                      </span>
                      <span className="min-w-0">
                        <span className="block truncate text-[0.82rem] font-medium text-ink">
                          {document.filename}
                        </span>
                        <span className="mt-0.5 block truncate font-mono text-[0.62rem] uppercase tracking-[0.1em] text-ink-soft">
                          {languageLabel[document.language]} · {document.page_count}p ·{" "}
                          {document.chunk_count}c
                        </span>
                      </span>
                    </button>
                    <button
                      type="button"
                      onClick={() => onPreview(document)}
                      className="flex shrink-0 items-center gap-1 rounded-full px-2 py-1.5 text-[0.68rem] font-medium text-ink-soft/70 transition hover:bg-ink/5 hover:text-teal"
                      aria-label={`View ${document.filename}`}
                      title={`View ${document.filename}`}
                    >
                      <Eye className="h-3.5 w-3.5" />
                      <span>View</span>
                    </button>
                  </div>
                </li>
              );
            })}
          </ul> : (
            <div className="px-3 py-8 text-center">
              <p className="text-sm font-medium text-ink">No matching documents</p>
              <p className="mt-1 text-xs text-ink-soft">Try another filename.</p>
            </div>
          )
        )}
      </div>

      <div className="border-t border-ink/10 p-3">
        {uploadNote ? (
          <div className="mb-2 flex items-start gap-2 rounded-xl border border-teal/20 bg-teal/10 px-3 py-2 text-[0.72rem] leading-relaxed text-teal-deep">
            <Check className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span className="flex-1">{uploadNote}</span>
            <button
              type="button"
              onClick={onDismissUploadNote}
              className="rounded-full p-0.5 hover:bg-teal/10"
              aria-label="Dismiss upload message"
            >
              <X className="h-3 w-3" />
            </button>
          </div>
        ) : null}
        {uploadError ? (
          <p className="mb-2 rounded-xl border border-rust/25 bg-rust/10 px-3 py-2 text-[0.72rem] leading-relaxed text-rust">
            {uploadError}
          </p>
        ) : null}
        <label
          onDragOver={(event) => {
            event.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(event) => {
            event.preventDefault();
            setDragging(false);
            chooseFile(event.dataTransfer.files[0]);
          }}
          className={`flex cursor-pointer flex-col items-center justify-center rounded-2xl border border-dashed px-3 py-4 text-center transition ${
            dragging
              ? "border-teal bg-teal/10"
              : "border-ink/20 bg-white/35 hover:border-teal/50 hover:bg-white/60"
          }`}
        >
          <input
            ref={inputRef}
            type="file"
            accept=".pdf,.txt,.md,.markdown,.docx"
            className="sr-only"
            disabled={uploading}
            onChange={(event) => chooseFile(event.target.files?.[0])}
          />
          {uploading ? (
            <Loader2 className="h-4 w-4 animate-spin text-teal" />
          ) : (
            <Upload className="h-4 w-4 text-ink-soft" />
          )}
          <span className="mt-1.5 text-[0.75rem] font-medium text-ink">
            {uploading ? "Extracting & indexing…" : "Upload policy"}
          </span>
          <span className="mt-0.5 font-mono text-[0.58rem] uppercase tracking-[0.14em] text-ink-soft">
            pdf · docx · md · txt
          </span>
        </label>
      </div>
    </aside>
  );
}
