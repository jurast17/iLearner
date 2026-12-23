"use client";

import React, { useRef, useState } from "react";
import { Eye, FileText, Loader2, Trash2, UploadCloud } from "lucide-react";
import { Badge, Button, Dialog } from "@/components/ui/primitives";
import { api, ApiError } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { cn, formatBytes } from "@/lib/utils";
import type { ProjectDocument, ProjectDocumentDetail } from "@/types/api";

interface DocumentPanelProps {
  projectId: string;
  documents: ProjectDocument[];
  selectedDocumentIds: string[];
  onToggleDocument: (docId: string) => void;
  onDocumentsChanged: () => Promise<void>;
}

export function DocumentPanel({
  projectId,
  documents,
  selectedDocumentIds,
  onToggleDocument,
  onDocumentsChanged,
}: DocumentPanelProps) {
  const { t } = useI18n();
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [previewDoc, setPreviewDoc] = useState<ProjectDocumentDetail | null>(null);
  const [loadingPreviewId, setLoadingPreviewId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  const handleFiles = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setError(null);
    setUploading(true);
    try {
      for (const file of Array.from(files)) {
        await api.uploadDocument(projectId, file);
      }
      await onDocumentsChanged();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t("documents.uploadFailed"));
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const handlePreview = async (docId: string) => {
    setError(null);
    setLoadingPreviewId(docId);
    try {
      const detail = await api.getDocument(projectId, docId);
      setPreviewDoc(detail);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t("documents.previewFailed"));
    } finally {
      setLoadingPreviewId(null);
    }
  };

  const handleDelete = async (doc: ProjectDocument) => {
    setError(null);
    setDeletingId(doc.id);
    try {
      await api.deleteDocument(projectId, doc.id);
      await onDocumentsChanged();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t("documents.deleteFailed"));
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <section className="flex flex-col h-full bg-[var(--surface-panel)]">
      <div className="px-4 py-3 border-b border-[var(--border-subtle)] flex items-center justify-between">
        <div>
          <h2 className="text-sm font-semibold text-[var(--text-primary)]">
            {t("documents.title")}
          </h2>
          <p className="text-xs text-[var(--text-muted)]">
            {t("documents.subtitle")}
          </p>
        </div>
        <Badge variant="neutral">{t("documents.fileCount", { count: documents.length })}</Badge>
      </div>

      <div className="p-4 space-y-3 flex-1 overflow-y-auto">
        {/* Dropzone */}
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            handleFiles(e.dataTransfer.files);
          }}
          onClick={() => !uploading && fileInputRef.current?.click()}
          role="button"
          tabIndex={0}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              fileInputRef.current?.click();
            }
          }}
          className={cn(
            "border-2 border-dashed rounded-[var(--radius-panel)] p-4 text-center cursor-pointer transition-colors bg-[var(--surface-window)]",
            dragging
              ? "border-[var(--accent-primary)] bg-[var(--accent-glow)]"
              : "border-[var(--border-strong)] hover:border-[var(--accent-primary)]"
          )}
        >
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,.docx,.txt"
            multiple
            className="hidden"
            onChange={(e) => handleFiles(e.target.files)}
          />
          <div className="flex flex-col items-center gap-1.5">
            {uploading ? (
              <Loader2 className="h-5 w-5 text-[var(--accent-primary)] animate-spin" />
            ) : (
              <UploadCloud className="h-5 w-5 text-[var(--accent-primary)]" />
            )}
            <p className="text-xs font-medium text-[var(--text-primary)]">
              {uploading ? t("documents.extractingText") : t("documents.dropPrompt")}
            </p>
            <p className="text-[11px] text-[var(--text-muted)]">
              {t("documents.dropHint")}
            </p>
          </div>
        </div>

        {error ? (
          <div className="text-xs text-[var(--status-danger)] bg-[var(--status-danger-bg)] border border-red-200 rounded-[var(--radius-control)] px-3 py-2">
            {error}
          </div>
        ) : null}

        {/* Document List */}
        {documents.length === 0 ? (
          <div className="rounded-[var(--radius-panel)] border border-[var(--border-subtle)] bg-[var(--surface-window)] p-5 text-center">
            <FileText className="h-6 w-6 text-[var(--text-muted)] mx-auto mb-1.5" />
            <p className="text-xs font-medium text-[var(--text-secondary)]">
              {t("documents.emptyTitle")}
            </p>
            <p className="text-[11px] text-[var(--text-muted)] mt-0.5">
              {t("documents.emptyBody")}
            </p>
          </div>
        ) : (
          <div className="space-y-2">
            {documents.map((doc) => {
              const checked = selectedDocumentIds.includes(doc.id);
              return (
                <div
                  key={doc.id}
                  className="rounded-[var(--radius-panel)] border border-[var(--border-subtle)] bg-[var(--surface-window)] p-3 shadow-[var(--shadow-subtle)]"
                >
                  <div className="flex items-start gap-2.5">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => onToggleDocument(doc.id)}
                      aria-label={t("documents.includeAria", { filename: doc.original_filename })}
                      className="mt-1 h-3.5 w-3.5 accent-[var(--accent-primary)] cursor-pointer"
                    />
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-2">
                        <Badge variant="accent" className="uppercase text-[10px]">
                          {doc.file_type}
                        </Badge>
                        <span
                          className="text-xs font-medium text-[var(--text-primary)] truncate"
                          title={doc.original_filename}
                        >
                          {doc.original_filename}
                        </span>
                      </div>
                      <p className="mt-1 text-[11px] text-[var(--text-muted)]">
                        {formatBytes(doc.file_size_bytes)} &middot;{" "}
                        {t("documents.charsExtracted", {
                          count: doc.text_length.toLocaleString(),
                        })}
                      </p>
                      {doc.text_preview ? (
                        <p className="mt-1.5 text-[11px] text-[var(--text-secondary)] line-clamp-2 bg-[var(--surface-panel)] rounded px-2 py-1 border border-[var(--border-subtle)]">
                          {doc.text_preview}
                        </p>
                      ) : null}
                    </div>
                  </div>

                  <div className="mt-2.5 flex items-center justify-end gap-1.5">
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => handlePreview(doc.id)}
                      disabled={loadingPreviewId === doc.id}
                    >
                      <Eye className="h-3.5 w-3.5" />
                      {loadingPreviewId === doc.id
                        ? t("documents.loading")
                        : t("documents.preview")}
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => handleDelete(doc)}
                      disabled={deletingId === doc.id}
                      className="text-[var(--status-danger)] hover:bg-[var(--status-danger-bg)] hover:text-[var(--status-danger)]"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                      {t("documents.delete")}
                    </Button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Extracted Text Preview Modal */}
      <Dialog
        open={Boolean(previewDoc)}
        onClose={() => setPreviewDoc(null)}
        title={previewDoc ? previewDoc.original_filename : t("documents.previewTitle")}
        description={
          previewDoc
            ? t("documents.previewMeta", {
                fileType: previewDoc.file_type.toUpperCase(),
                size: formatBytes(previewDoc.file_size_bytes),
                chars: previewDoc.text_length.toLocaleString(),
              })
            : undefined
        }
        maxWidthClass="max-w-2xl"
      >
        <div className="max-h-[60vh] overflow-y-auto rounded-[var(--radius-control)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] p-4">
          <pre className="whitespace-pre-wrap break-words text-xs font-mono text-[var(--text-primary)] leading-relaxed">
            {previewDoc?.extracted_text || t("documents.noExtractableText")}
          </pre>
        </div>
      </Dialog>
    </section>
  );
}
