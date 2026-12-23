"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  FileSearch,
  Loader2,
  PenTool,
  ShieldCheck,
  Sparkles,
  Trash2,
  Wand2,
} from "lucide-react";
import { Badge, Button, Card, Select, ShimmerProgressBar } from "@/components/ui/primitives";
import { api, ApiError } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { cn, formatRelativeDate } from "@/lib/utils";
import type {
  VerificationIssue,
  VerificationLayer,
  VerificationReportRead,
  VerificationReportSummary,
  WritingDraftSummary,
} from "@/types/api";

interface VerificationTabProps {
  projectId: string;
  onOpenInEditor: (draftId: string, sectionId: string | null, highlightText: string | null) => void;
  onSendToPerformer: (
    draftId: string,
    sectionId: string | null,
    issues: VerificationIssue[]
  ) => void;
}

export function VerificationTab({
  projectId,
  onOpenInEditor,
  onSendToPerformer,
}: VerificationTabProps) {
  const { locale, t } = useI18n();
  const tRef = useRef(t);
  useEffect(() => {
    tRef.current = t;
  }, [t]);
  const [drafts, setDrafts] = useState<WritingDraftSummary[]>([]);
  const [selectedDraftId, setSelectedDraftId] = useState<string>("");
  const [history, setHistory] = useState<VerificationReportSummary[]>([]);
  const [activeReport, setActiveReport] = useState<VerificationReportRead | null>(null);

  const [checkSimilarity, setCheckSimilarity] = useState(true);
  const [checkCitations, setCheckCitations] = useState(true);
  const [checkClaims, setCheckClaims] = useState(true);
  const [checkStyle, setCheckStyle] = useState(true);
  const [includeOnlineSnippets, setIncludeOnlineSnippets] = useState(false);

  const [layerFilter, setLayerFilter] = useState<"all" | VerificationLayer>("all");
  const [selectedIssueIds, setSelectedIssueIds] = useState<string[]>([]);
  const [running, setRunning] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const loadReportsForDraft = useCallback(async (draftId: string) => {
    if (!draftId) {
      setHistory([]);
      setActiveReport(null);
      return;
    }
    const list = await api.listVerificationReports(draftId);
    setHistory(list);
    if (list.length > 0) {
      const full = await api.getVerificationReport(list[0].id);
      setActiveReport(full);
    } else {
      setActiveReport(null);
    }
  }, []);

  useEffect(() => {
    let active = true;
    async function init() {
      try {
        const draftList = await api.listDrafts(projectId);
        if (!active) return;
        setDrafts(draftList);
        if (draftList.length > 0) {
          const firstId = draftList[0].id;
          setSelectedDraftId(firstId);
          await loadReportsForDraft(firstId);
        }
      } catch (err) {
        if (active) {
          setErrorMessage(
            err instanceof ApiError ? err.message : tRef.current("verification.messages.loadFailed")
          );
        }
      }
    }
    void init();
    return () => {
      active = false;
    };
  }, [projectId, loadReportsForDraft]);

  const handleDraftChange = async (draftId: string) => {
    setSelectedDraftId(draftId);
    setSelectedIssueIds([]);
    setLayerFilter("all");
    setErrorMessage(null);
    try {
      await loadReportsForDraft(draftId);
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.message : t("verification.messages.loadFailed")
      );
    }
  };

  const handleSelectHistory = async (reportId: string) => {
    if (!reportId) return;
    setErrorMessage(null);
    try {
      const full = await api.getVerificationReport(reportId);
      setActiveReport(full);
      setSelectedIssueIds([]);
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.message : t("verification.messages.loadFailed")
      );
    }
  };

  const handleRunVerification = async () => {
    if (!selectedDraftId || running) return;
    setRunning(true);
    setErrorMessage(null);
    setStatusMessage(null);
    setSelectedIssueIds([]);
    try {
      const report = await api.verifyDraft(selectedDraftId, {
        check_similarity: checkSimilarity,
        check_citations: checkCitations,
        check_claims: checkClaims,
        check_style: checkStyle,
        include_online_snippets: includeOnlineSnippets,
      });
      setActiveReport(report);
      const list = await api.listVerificationReports(selectedDraftId);
      setHistory(list);
      setStatusMessage(
        t("verification.messages.completed", { total: report.summary.total_issues })
      );
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.message : t("verification.messages.failed")
      );
    } finally {
      setRunning(false);
    }
  };

  const handleDeleteReport = async () => {
    if (!activeReport) return;
    try {
      await api.deleteVerificationReport(activeReport.id);
      await loadReportsForDraft(selectedDraftId);
      setStatusMessage(t("verification.messages.deleted"));
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.message : t("verification.messages.loadFailed")
      );
    }
  };

  const filteredIssues = useMemo(() => {
    const issues = activeReport?.issues || [];
    if (layerFilter === "all") return issues;
    return issues.filter((i) => i.layer === layerFilter);
  }, [activeReport, layerFilter]);

  const selectedIssues = useMemo(
    () => (activeReport?.issues || []).filter((i) => selectedIssueIds.includes(i.id)),
    [activeReport, selectedIssueIds]
  );

  return (
    <div className="p-6 max-w-6xl w-full mx-auto space-y-5 overflow-y-auto h-full">
      {/* Top Action Bar */}
      <Card className="p-4 bg-[var(--surface-panel)] space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-[var(--accent-primary)]" />
              <h2 className="text-base font-semibold text-[var(--text-primary)]">
                {t("verification.title")}
              </h2>
            </div>
            <p className="text-xs text-[var(--text-secondary)] mt-0.5">
              {t("verification.subtitle")}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Select
              className="h-8 text-xs min-w-52"
              aria-label={t("verification.draftSelectAria")}
              value={selectedDraftId}
              onChange={(e) => void handleDraftChange(e.target.value)}
            >
              {drafts.length === 0 ? (
                <option value="">{t("verification.noDrafts")}</option>
              ) : (
                drafts.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.title} ({d.total_words} w)
                  </option>
                ))
              )}
            </Select>

            {history.length > 0 ? (
              <Select
                className="h-8 text-xs"
                aria-label={t("verification.historySelectAria")}
                value={activeReport?.id || ""}
                onChange={(e) => void handleSelectHistory(e.target.value)}
              >
                {history.map((h) => (
                  <option key={h.id} value={h.id}>
                    {formatRelativeDate(h.created_at, locale)} ({h.summary.total_issues})
                  </option>
                ))}
              </Select>
            ) : null}

            <Button
              size="sm"
              disabled={running || !selectedDraftId}
              onClick={() => void handleRunVerification()}
            >
              {running ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Sparkles className="h-3.5 w-3.5" />
              )}
              {running ? t("verification.running") : t("verification.runDiagnostics")}
            </Button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-4 text-xs text-[var(--text-secondary)] pt-1 border-t border-[var(--border-subtle)]">
          <label className="inline-flex items-center gap-1.5 cursor-pointer">
            <input
              type="checkbox"
              checked={checkSimilarity}
              onChange={(e) => setCheckSimilarity(e.target.checked)}
              className="h-3.5 w-3.5 accent-[var(--accent-primary)]"
            />
            {t("verification.layers.similarity")}
          </label>
          <label className="inline-flex items-center gap-1.5 cursor-pointer">
            <input
              type="checkbox"
              checked={checkCitations}
              onChange={(e) => setCheckCitations(e.target.checked)}
              className="h-3.5 w-3.5 accent-[var(--accent-primary)]"
            />
            {t("verification.layers.citations")}
          </label>
          <label className="inline-flex items-center gap-1.5 cursor-pointer">
            <input
              type="checkbox"
              checked={checkClaims}
              onChange={(e) => setCheckClaims(e.target.checked)}
              className="h-3.5 w-3.5 accent-[var(--accent-primary)]"
            />
            {t("verification.layers.claims")}
          </label>
          <label className="inline-flex items-center gap-1.5 cursor-pointer">
            <input
              type="checkbox"
              checked={checkStyle}
              onChange={(e) => setCheckStyle(e.target.checked)}
              className="h-3.5 w-3.5 accent-[var(--accent-primary)]"
            />
            {t("verification.layers.style")}
          </label>
          <label className="inline-flex items-center gap-1.5 cursor-pointer">
            <input
              type="checkbox"
              checked={includeOnlineSnippets}
              onChange={(e) => setIncludeOnlineSnippets(e.target.checked)}
              className="h-3.5 w-3.5 accent-[var(--accent-primary)]"
            />
            {t("verification.layers.onlineSnippets")}
          </label>
        </div>
      </Card>

      {running ? <ShimmerProgressBar indeterminate className="h-2" /> : null}

      {/* Honest Scope Disclosure */}
      <div className="rounded-[var(--radius-control)] border border-[var(--border-strong)] bg-[var(--surface-panel)] px-4 py-2.5 text-xs text-[var(--text-primary)] flex items-start gap-2 shadow-[var(--shadow-subtle)]">
        <FileSearch className="h-4 w-4 text-[var(--accent-primary)] shrink-0 mt-0.5" />
        <div>
          <span className="font-semibold">{t("verification.scopeBannerTitle")}</span>{" "}
          <span>{activeReport?.scope_summary || t("verification.scopeDefault")}</span>
        </div>
      </div>

      {statusMessage ? (
        <div className="rounded-[var(--radius-control)] border border-green-200 bg-[var(--status-success-bg)] px-4 py-2 text-xs text-[var(--status-success)] flex items-center gap-2">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{statusMessage}</span>
        </div>
      ) : null}

      {errorMessage ? (
        <div className="rounded-[var(--radius-control)] border border-red-200 bg-[var(--status-danger-bg)] px-4 py-2 text-xs text-[var(--status-danger)] flex items-center gap-2">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span>{errorMessage}</span>
        </div>
      ) : null}

      {!activeReport ? (
        <Card className="p-8 text-center text-xs text-[var(--text-muted)]">
          {drafts.length === 0 ? t("verification.noDrafts") : t("verification.noReportsYet")}
        </Card>
      ) : (
        <>
          {/* Summary Metric Cards */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <Card className="p-3.5 bg-[var(--surface-panel)]">
              <p className="text-[11px] text-[var(--text-muted)]">
                {t("verification.metrics.similarity")}
              </p>
              <p className="text-xl font-semibold text-[var(--text-primary)] mt-0.5">
                {activeReport.summary.similarity_match_count}
              </p>
            </Card>
            <Card className="p-3.5 bg-[var(--surface-panel)]">
              <p className="text-[11px] text-[var(--text-muted)]">
                {t("verification.metrics.citations")}
              </p>
              <p className="text-xl font-semibold text-[var(--text-primary)] mt-0.5">
                {activeReport.summary.citation_issue_count}
              </p>
            </Card>
            <Card className="p-3.5 bg-[var(--surface-panel)]">
              <p className="text-[11px] text-[var(--text-muted)]">
                {t("verification.metrics.claims")}
              </p>
              <p className="text-xl font-semibold text-[var(--text-primary)] mt-0.5">
                {activeReport.summary.unsupported_claim_count +
                  activeReport.summary.terminology_issue_count}
              </p>
            </Card>
            <Card className="p-3.5 bg-[var(--surface-panel)]">
              <p className="text-[11px] text-[var(--text-muted)]">
                {t("verification.metrics.style")}
              </p>
              <p className="text-xl font-semibold text-[var(--text-primary)] mt-0.5">
                {activeReport.summary.style_warning_count}
              </p>
            </Card>
          </div>

          {/* Filter Pills + Batch Performer Action */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              {(
                [
                  { id: "all", label: t("verification.filterAll", { count: activeReport.issues.length }) },
                  { id: "similarity", label: t("verification.layers.similarity") },
                  { id: "citations", label: t("verification.layers.citations") },
                  { id: "claims", label: t("verification.layers.claims") },
                  { id: "style", label: t("verification.layers.style") },
                ] as const
              ).map((pill) => (
                <button
                  key={pill.id}
                  type="button"
                  onClick={() => setLayerFilter(pill.id)}
                  className={cn(
                    "px-2.5 py-1 text-xs font-medium rounded-full border cursor-pointer transition-colors",
                    layerFilter === pill.id
                      ? "bg-[var(--accent-primary)] text-white border-[var(--accent-primary)]"
                      : "bg-[var(--surface-panel)] text-[var(--text-secondary)] border-[var(--border-subtle)] hover:text-[var(--text-primary)]"
                  )}
                >
                  {pill.label}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-2">
              {selectedIssues.length > 0 ? (
                <Button
                  size="sm"
                  onClick={() =>
                    onSendToPerformer(
                      selectedDraftId,
                      selectedIssues[0].section_id,
                      selectedIssues
                    )
                  }
                >
                  <Wand2 className="h-3.5 w-3.5" />
                  {t("verification.fixSelectedCount", { count: selectedIssues.length })}
                </Button>
              ) : null}
              <Button
                variant="ghost"
                size="sm"
                onClick={() => void handleDeleteReport()}
                className="text-[var(--status-danger)] hover:bg-[var(--status-danger-bg)]"
              >
                <Trash2 className="h-3.5 w-3.5" />
                {t("verification.deleteReport")}
              </Button>
            </div>
          </div>

          {/* Findings List */}
          {filteredIssues.length === 0 ? (
            <Card className="p-6 text-center text-xs text-[var(--text-muted)]">
              {t("verification.noIssues")}
            </Card>
          ) : (
            <div className="space-y-2.5">
              {filteredIssues.map((issue) => {
                const checked = selectedIssueIds.includes(issue.id);
                return (
                  <Card key={issue.id} className="p-4 space-y-2">
                    <div className="flex items-start gap-2.5">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() =>
                          setSelectedIssueIds((prev) =>
                            prev.includes(issue.id)
                              ? prev.filter((id) => id !== issue.id)
                              : [...prev, issue.id]
                          )
                        }
                        className="mt-1 h-3.5 w-3.5 accent-[var(--accent-primary)]"
                      />
                      <div className="flex-1 min-w-0 space-y-1.5">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Badge
                              variant={
                                issue.severity === "high"
                                  ? "danger"
                                  : issue.severity === "medium"
                                  ? "warning"
                                  : "neutral"
                              }
                            >
                              {t(`studio.severities.${issue.severity}`)}
                            </Badge>
                            <Badge variant="accent">
                              {t(`verification.layers.${issue.layer}`)}
                            </Badge>
                            {issue.section_heading ? (
                              <Badge variant="neutral">{issue.section_heading}</Badge>
                            ) : null}
                          </div>

                          <div className="flex items-center gap-1.5">
                            {issue.section_id ? (
                              <>
                                <Button
                                  variant="outline"
                                  size="sm"
                                  onClick={() =>
                                    onOpenInEditor(
                                      selectedDraftId,
                                      issue.section_id,
                                      issue.quoted_span
                                    )
                                  }
                                >
                                  <PenTool className="h-3 w-3" />
                                  {t("verification.openInEditor")}
                                </Button>
                                <Button
                                  variant="secondary"
                                  size="sm"
                                  onClick={() =>
                                    onSendToPerformer(selectedDraftId, issue.section_id, [issue])
                                  }
                                >
                                  <Wand2 className="h-3 w-3" />
                                  {t("verification.fixWithPerformer")}
                                </Button>
                              </>
                            ) : null}
                          </div>
                        </div>

                        <p className="text-xs text-[var(--text-primary)]">{issue.description}</p>

                        {issue.quoted_span ? (
                          <p className="text-[11px] font-mono bg-[var(--surface-panel)] border border-[var(--border-subtle)] rounded px-2.5 py-1.5 text-[var(--text-secondary)]">
                            &ldquo;{issue.quoted_span}&rdquo;
                          </p>
                        ) : null}

                        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--text-muted)]">
                          <span>
                            {t("studio.fixLabel")} {issue.suggested_action}
                          </span>
                          {issue.source_attribution ? (
                            <span className="inline-flex items-center gap-1">
                              {t("verification.sourceLabel")} {issue.source_attribution}
                              {issue.source_url ? (
                                <a
                                  href={issue.source_url}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="text-[var(--accent-primary)] hover:underline inline-flex items-center"
                                >
                                  <ExternalLink className="h-3 w-3 ml-0.5" />
                                </a>
                              ) : null}
                            </span>
                          ) : null}
                        </div>
                      </div>
                    </div>
                  </Card>
                );
              })}
            </div>
          )}
        </>
      )}
    </div>
  );
}
