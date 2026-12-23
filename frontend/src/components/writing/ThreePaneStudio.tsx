"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  BookOpen,
  CheckCircle2,
  Download,
  History,
  Loader2,
  Play,
  Presentation,
  RefreshCw,
  Save,
  ShieldCheck,
  Sparkles,
  Square,
  Wand2,
} from "lucide-react";
import { Badge, Button, Card, Select, ShimmerProgressBar, Textarea } from "@/components/ui/primitives";
import { api, ApiError } from "@/lib/api";
import {
  streamSectionDraft,
  streamSectionPipeline,
  streamSectionRevise,
} from "@/lib/sse";
import { useI18n } from "@/lib/i18n";
import { cn, formatRelativeDate } from "@/lib/utils";
import type {
  DraftCitationCheckResponse,
  DraftSectionRead,
  EvaluatorIssue,
  MaverickSuggestion,
  ProjectSourceRead,
  SectionVersionRead,
  WritingDraftDetail,
} from "@/types/api";

interface ThreePaneStudioProps {
  draft: WritingDraftDetail;
  sources: ProjectSourceRead[];
  initialSectionId?: string | null;
  highlightText?: string | null;
  initialReviseGuidance?: string | null;
  onClearDiagnostic?: () => void;
  onDraftChanged: () => Promise<void>;
  onOpenOutlineBuilder: () => void;
  onGeneratePresentation?: (draftId: string) => void;
}

const CITATION_TOKEN_SCAN = /\[@([^\]]+)\]/g;

export function ThreePaneStudio({
  draft,
  sources,
  initialSectionId,
  highlightText,
  initialReviseGuidance,
  onClearDiagnostic,
  onDraftChanged,
  onOpenOutlineBuilder,
  onGeneratePresentation,
}: ThreePaneStudioProps) {
  const { locale, t } = useI18n();
  const [selectedSectionId, setSelectedSectionId] = useState<string>(
    initialSectionId || draft.sections[0]?.id || ""
  );
  const activeSection: DraftSectionRead | undefined = useMemo(
    () => draft.sections.find((s) => s.id === selectedSectionId) || draft.sections[0],
    [draft.sections, selectedSectionId]
  );

  const [editorText, setEditorText] = useState<string>(activeSection?.content_markdown || "");
  const [versions, setVersions] = useState<SectionVersionRead[]>([]);
  const [selectedVersionId, setSelectedVersionId] = useState<string>("");
  const [drawerTab, setDrawerTab] = useState<"evaluator" | "maverick" | "sources">("evaluator");
  const [selectedIssueIds, setSelectedIssueIds] = useState<string[]>([]);
  const [selectedSuggestionIds, setSelectedSuggestionIds] = useState<string[]>([]);

  const [streamingStage, setStreamingStage] = useState<string | null>(null);
  const [reviewing, setReviewing] = useState(false);
  const [savingEdit, setSavingEdit] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [citationAudit, setCitationAudit] = useState<DraftCitationCheckResponse | null>(null);
  const [hoveredSourceId, setHoveredSourceId] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const abortRef = React.useRef<AbortController | null>(null);

  // Sync editor when user switches active section
  const activeSectionId = activeSection?.id || "";
  const activeSectionContent = activeSection?.content_markdown || "";

  useEffect(() => {
    let active = true;
    async function loadSectionData() {
      if (!activeSectionId) return;
      try {
        const list = await api.listSectionVersions(activeSectionId);
        if (active) {
          setEditorText(activeSectionContent);
          setVersions(list);
          setSelectedVersionId(list[0]?.id || "");
          setSelectedIssueIds([]);
          setSelectedSuggestionIds([]);
        }
      } catch {
        // ignore transient errors
      }
    }
    void loadSectionData();
    return () => {
      active = false;
    };
  }, [activeSectionId, activeSectionContent]);

  const refreshVersions = useCallback(async (secId: string) => {
    try {
      const list = await api.listSectionVersions(secId);
      setVersions(list);
      setSelectedVersionId(list[0]?.id || "");
    } catch {
      // ignore
    }
  }, []);

  const sourceById = useMemo(
    () => new Map(sources.map((s) => [s.id, s])),
    [sources]
  );

  // Extract [@...] tokens from current editorText for real-time citation chips
  const detectedTokens = useMemo(() => {
    const items: Array<{ raw: string; sourceId: string; isValid: boolean }> = [];
    const seen = new Set<string>();
    for (const m of editorText.matchAll(CITATION_TOKEN_SCAN)) {
      const inner = m[1].trim();
      const sourceId = inner.split(",")[0].trim();
      const key = `${sourceId}`;
      if (!seen.has(key)) {
        seen.add(key);
        items.push({
          raw: m[0],
          sourceId,
          isValid: sourceById.has(sourceId),
        });
      }
    }
    return items;
  }, [editorText, sourceById]);

  // Latest Evaluator & Maverick outputs for active section from draft.agent_runs
  const latestEvaluator = useMemo(() => {
    if (!activeSection) return null;
    const run = draft.agent_runs.find(
      (r) => r.section_id === activeSection.id && r.agent_role === "evaluation" && r.structured_output_json
    );
    if (!run?.structured_output_json) return null;
    return run.structured_output_json as {
      overall_assessment?: string;
      revision_required?: boolean;
      issues?: EvaluatorIssue[];
    };
  }, [draft.agent_runs, activeSection]);

  const latestMaverick = useMemo(() => {
    if (!activeSection) return null;
    const run = draft.agent_runs.find(
      (r) => r.section_id === activeSection.id && r.agent_role === "creative" && r.structured_output_json
    );
    if (!run?.structured_output_json) return null;
    return run.structured_output_json as { suggestions?: MaverickSuggestion[] };
  }, [draft.agent_runs, activeSection]);

  const sortedIssues = useMemo(() => {
    const rank: Record<string, number> = { high: 0, medium: 1, low: 2 };
    const list = [...(latestEvaluator?.issues || [])];
    return list.sort((a, b) => (rank[a.severity] ?? 3) - (rank[b.severity] ?? 3));
  }, [latestEvaluator]);

  const telemetry = useMemo(() => {
    return draft.agent_runs.reduce(
      (acc, r) => ({
        prompt: acc.prompt + (r.prompt_tokens || 0),
        completion: acc.completion + (r.completion_tokens || 0),
        cost: acc.cost + (r.estimated_cost_usd || 0),
      }),
      { prompt: 0, completion: 0, cost: 0 }
    );
  }, [draft.agent_runs]);

  const totalTargetWords = draft.sections.reduce((acc, s) => acc + (s.target_words || 0), 0);
  const progressPct =
    totalTargetWords > 0
      ? Math.min(100, Math.round((draft.total_words / totalTargetWords) * 100))
      : 0;

  const handleStreamAction = async (
    mode: "draft" | "revise" | "pipeline",
    guidanceOverride?: string
  ) => {
    if (!activeSection || streamingStage) return;
    setErrorMessage(null);
    setStatusMessage(null);
    setStreamingStage(
      mode === "pipeline" ? t("studio.stages.starting") : t(`studio.stages.${mode}`)
    );
    let streamedBuffer = "";
    let activeCycle = -1;

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      const common = {
        sectionId: activeSection.id,
        signal: controller.signal,
        onStage: (st: { stage: string; cycle: number; model_used?: string }) => {
          const localizedStage = t(`studio.stages.${st.stage}`);
          const stageText = localizedStage.startsWith("studio.stages.")
            ? st.stage
            : localizedStage;
          setStreamingStage(`${stageText} (${st.cycle})`);
          if (st.stage === "drafting" || st.stage === "revising") {
            streamedBuffer = "";
            activeCycle = st.cycle;
          }
        },
        onDelta: (chunk: string, cycle?: number) => {
          if (cycle !== undefined && cycle !== activeCycle) {
            streamedBuffer = "";
            activeCycle = cycle;
          }
          streamedBuffer += chunk;
          setEditorText(streamedBuffer);
        },
        onCitationCheck: (res: { is_valid: boolean; violations: Array<{ token: string }> }) => {
          if (!res.is_valid) {
            setErrorMessage(
              t("studio.messages.citationFlagged", {
                tokens: res.violations.map((v) => v.token).join(", "),
              })
            );
          }
        },
        onError: (err: { code: string; detail: string }) => {
          setErrorMessage(`${err.code}: ${err.detail}`);
        },
        onDone: async () => {
          await onDraftChanged();
          await refreshVersions(activeSection.id);
        },
      };

      if (mode === "draft") {
        await streamSectionDraft(common);
        setStatusMessage(t("studio.messages.drafted", { heading: activeSection.heading }));
      } else if (mode === "revise") {
        await streamSectionRevise({
          ...common,
          issueIds: selectedIssueIds,
          suggestionIds: selectedSuggestionIds,
          userGuidance: guidanceOverride,
        });
        setStatusMessage(t("studio.messages.revised", { heading: activeSection.heading }));
      } else {
        await streamSectionPipeline({
          ...common,
          maxCycles: draft.max_revision_cycles,
        });
        setStatusMessage(t("studio.messages.pipelineDone", { heading: activeSection.heading }));
      }
      await onDraftChanged();
      await refreshVersions(activeSection.id);
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        setErrorMessage(err instanceof ApiError ? err.message : t("studio.messages.streamFailed"));
      }
    } finally {
      abortRef.current = null;
      setStreamingStage(null);
    }
  };

  const handleRunReview = async () => {
    if (!activeSection) return;
    setReviewing(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const res = await api.reviewSection(activeSection.id);
      await onDraftChanged();
      setDrawerTab("evaluator");
      setStatusMessage(
        t("studio.messages.reviewComplete", {
          assessment: t(`studio.assessmentLabels.${res.evaluator.overall_assessment}`),
          issues: res.evaluator.issues.length,
          suggestions: res.maverick.suggestions.length,
        })
      );
    } catch (err) {
      setErrorMessage(err instanceof ApiError ? err.message : t("studio.messages.reviewFailed"));
    } finally {
      setReviewing(false);
    }
  };

  const handleSaveEdit = async () => {
    if (!activeSection) return;
    setSavingEdit(true);
    setErrorMessage(null);
    try {
      await api.updateSection(activeSection.id, {
        content_markdown: editorText,
        change_summary: "Manual studio edit",
      });
      await onDraftChanged();
      await refreshVersions(activeSection.id);
      setStatusMessage(t("studio.messages.savedEdit"));
    } catch (err) {
      setErrorMessage(err instanceof ApiError ? err.message : t("studio.messages.saveFailed"));
    } finally {
      setSavingEdit(false);
    }
  };

  const handleRestoreVersion = async () => {
    if (!activeSection || !selectedVersionId) return;
    setErrorMessage(null);
    try {
      const restored = await api.restoreSectionVersion(activeSection.id, selectedVersionId);
      setEditorText(restored.content_markdown);
      await onDraftChanged();
      await refreshVersions(activeSection.id);
      setStatusMessage(t("studio.messages.restoredVersion"));
    } catch (err) {
      setErrorMessage(err instanceof ApiError ? err.message : t("studio.messages.restoreFailed"));
    }
  };

  const handleCitationCheck = async () => {
    setErrorMessage(null);
    try {
      const res = await api.checkDraftCitations(draft.id);
      setCitationAudit(res);
      if (res.is_export_ready) {
        setStatusMessage(
          t("studio.messages.auditPassed", { count: res.valid_cited_source_ids.length })
        );
      } else {
        setErrorMessage(
          t("studio.messages.auditFailed", { count: res.violations.length })
        );
      }
    } catch (err) {
      setErrorMessage(err instanceof ApiError ? err.message : t("studio.messages.auditRequestFailed"));
    }
  };

  const handleExportDocx = async () => {
    setExporting(true);
    setErrorMessage(null);
    try {
      const { blob, filename } = await api.exportDocx(draft.id, {
        citation_style: draft.citation_style,
      });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setStatusMessage(
        t("studio.messages.exportedDocx", {
          filename,
          style: draft.citation_style.toUpperCase(),
        })
      );
    } catch (err) {
      setErrorMessage(err instanceof ApiError ? err.message : t("studio.messages.exportFailed"));
    } finally {
      setExporting(false);
    }
  };

  const insertCitationToken = (sourceId: string) => {
    const token = ` [@${sourceId}]`;
    setEditorText((prev) => `${prev}${token}`);
    setStatusMessage(t("studio.messages.insertedCitation", { id: sourceId }));
  };

  const statusBadgeVariant = (status: string): "neutral" | "accent" | "warning" | "success" => {
    if (status === "approved") return "success";
    if (status === "needs_revision") return "warning";
    if (status === "drafted") return "accent";
    return "neutral";
  };

  if (draft.sections.length === 0) {
    return (
      <div className="p-8 text-center space-y-3">
        <p className="text-sm text-[var(--text-secondary)]">
          {t("studio.noSections")}
        </p>
        <Button onClick={onOpenOutlineBuilder}>
          <ArrowLeft className="h-4 w-4" />
          {t("studio.backToOutline")}
        </Button>
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 h-full min-h-0">
      {/* LEFT PANE: Outline Navigator */}
      <aside className="lg:col-span-3 border-r aero-glass-panel flex flex-col min-h-0">
        <div className="p-3 border-b border-[var(--border-subtle)] space-y-2">
          <div className="flex items-center justify-between gap-2">
            <Button variant="ghost" size="sm" onClick={onOpenOutlineBuilder}>
              <ArrowLeft className="h-3.5 w-3.5" />
              {t("studio.outline")}
            </Button>
            <Badge variant="neutral">{draft.citation_style.toUpperCase()}</Badge>
          </div>
          <div>
            <div className="flex items-center justify-between text-[11px] text-[var(--text-secondary)] mb-1">
              <span>{t("studio.progress", { words: draft.total_words })}</span>
              <span>
                {totalTargetWords > 0
                  ? t("studio.progressOfTarget", { pct: progressPct, target: totalTargetWords })
                  : ""}
              </span>
            </div>
            <ShimmerProgressBar
              value={progressPct}
              indeterminate={Boolean(streamingStage)}
              className="h-2"
            />
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-2 space-y-1.5">
          {draft.sections.map((sec) => {
            const isSelected = sec.id === activeSection?.id;
            return (
              <button
                key={sec.id}
                type="button"
                onClick={() => setSelectedSectionId(sec.id)}
                className={cn(
                  "w-full text-left p-2.5 rounded-[var(--radius-control)] border transition-colors cursor-pointer",
                  sec.level > 1 ? "pl-5" : "",
                  isSelected
                    ? "bg-[var(--surface-window)] border-[var(--accent-primary)] shadow-[var(--shadow-subtle)]"
                    : "bg-transparent border-transparent hover:bg-[var(--surface-toolbar)]"
                )}
              >
                <div className="flex items-start justify-between gap-2">
                  <span className="text-xs font-medium text-[var(--text-primary)] line-clamp-2">
                    {sec.section_order}. {sec.heading}
                  </span>
                </div>
                <div className="mt-1.5 flex items-center justify-between gap-1">
                  <Badge variant={statusBadgeVariant(sec.status)} className="text-[10px]">
                    {t(`studio.statuses.${sec.status}`)}
                  </Badge>
                  <span className="text-[10px] text-[var(--text-muted)]">
                    {sec.word_count}/{sec.target_words || "?"}w
                  </span>
                </div>
              </button>
            );
          })}
        </div>
      </aside>

      {/* CENTER PANE: Section Editor & Live Stream */}
      <section className="lg:col-span-5 border-r border-[var(--border-subtle)] bg-[var(--surface-window)] flex flex-col min-h-0">
        {/* Operational Toolbar */}
        <div className="p-2.5 border-b aero-chrome flex flex-wrap items-center gap-1.5">
          {streamingStage ? (
            <Button
              variant="danger"
              size="sm"
              onClick={() => abortRef.current?.abort()}
            >
              <Square className="h-3.5 w-3.5" />
              {t("studio.stop", { stage: streamingStage })}
            </Button>
          ) : (
            <>
              <Button size="sm" onClick={() => void handleStreamAction("draft")}>
                <Sparkles className="h-3.5 w-3.5" />
                {t("studio.draft")}
              </Button>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => void handleStreamAction("pipeline")}
                title={t("studio.runPipelineTitle")}
              >
                <Play className="h-3.5 w-3.5" />
                {t("studio.runPipeline")}
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={reviewing || !editorText.trim()}
                onClick={() => void handleRunReview()}
              >
                {reviewing ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <RefreshCw className="h-3.5 w-3.5" />
                )}
                {t("studio.review")}
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={!editorText.trim()}
                onClick={() => void handleStreamAction("revise")}
              >
                <Wand2 className="h-3.5 w-3.5" />
                {t("studio.revise")}
              </Button>
            </>
          )}

          <Button
            variant="outline"
            size="sm"
            disabled={savingEdit}
            onClick={() => void handleSaveEdit()}
          >
            <Save className="h-3.5 w-3.5" />
            {t("studio.save")}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => void handleCitationCheck()}
          >
            <ShieldCheck className="h-3.5 w-3.5" />
            {t("studio.audit")}
          </Button>
          <div className="ml-auto flex items-center gap-1.5">
            {onGeneratePresentation ? (
              <Button
                variant="outline"
                size="sm"
                disabled={draft.total_words === 0}
                onClick={() => onGeneratePresentation(draft.id)}
                title={
                  draft.total_words === 0
                    ? t("studio.generatePresentationDisabledTooltip")
                    : t("studio.generatePresentation")
                }
              >
                <Presentation className="h-3.5 w-3.5" />
                {t("studio.generatePresentation")}
              </Button>
            ) : null}
            <Button
              variant="primary"
              size="sm"
              disabled={exporting}
              onClick={() => void handleExportDocx()}
            >
              {exporting ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Download className="h-3.5 w-3.5" />
              )}
              {t("studio.exportDocx")}
            </Button>
          </div>
        </div>

        {/* Section Header + Version Selector */}
        {activeSection ? (
          <div className="px-4 py-2 border-b border-[var(--border-subtle)] flex flex-wrap items-center justify-between gap-2">
            <div className="min-w-0">
              <h2 className="text-sm font-semibold text-[var(--text-primary)] truncate">
                {activeSection.heading}
              </h2>
              {activeSection.instructions ? (
                <p className="text-[11px] text-[var(--text-muted)] truncate">
                  {activeSection.instructions}
                </p>
              ) : null}
            </div>

            {versions.length > 0 ? (
              <div className="flex items-center gap-1.5">
                <History className="h-3.5 w-3.5 text-[var(--text-muted)]" />
                <Select
                  className="h-7 text-[11px]"
                  aria-label={t("studio.versionsAria")}
                  value={selectedVersionId}
                  onChange={(e) => setSelectedVersionId(e.target.value)}
                >
                  {versions.map((v) => (
                    <option key={v.id} value={v.id}>
                      v{v.version_number} ({v.created_by}) - {formatRelativeDate(v.created_at, locale)}
                    </option>
                  ))}
                </Select>
                <Button
                  variant="outline"
                  size="sm"
                  className="h-7 px-2 text-[11px]"
                  onClick={() => void handleRestoreVersion()}
                >
                  {t("studio.restore")}
                </Button>
              </div>
            ) : null}
          </div>
        ) : null}

        {statusMessage ? (
          <div className="mx-4 mt-2 rounded-[var(--radius-control)] border border-green-200 bg-[var(--status-success-bg)] px-3 py-1.5 text-xs text-[var(--status-success)] flex items-center gap-1.5">
            <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
            <span>{statusMessage}</span>
          </div>
        ) : null}

        {errorMessage ? (
          <div className="mx-4 mt-2 rounded-[var(--radius-control)] border border-red-200 bg-[var(--status-danger-bg)] px-3 py-1.5 text-xs text-[var(--status-danger)] flex items-center gap-1.5">
            <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
            <span>{errorMessage}</span>
          </div>
        ) : null}

        {highlightText || initialReviseGuidance ? (
          <div className="mx-4 mt-2 rounded-[var(--radius-control)] border border-[var(--border-strong)] bg-[var(--accent-glow)] px-3 py-2 text-xs space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold text-[var(--text-primary)]">
                {t("verification.diagnosticBannerTitle")}
              </span>
              <div className="flex items-center gap-1.5">
                {initialReviseGuidance ? (
                  <Button
                    size="sm"
                    disabled={Boolean(streamingStage)}
                    onClick={() => void handleStreamAction("revise", initialReviseGuidance)}
                  >
                    <Wand2 className="h-3 w-3" />
                    {t("verification.fixWithPerformer")}
                  </Button>
                ) : null}
                {onClearDiagnostic ? (
                  <Button variant="ghost" size="sm" onClick={onClearDiagnostic}>
                    {t("verification.dismissHighlight")}
                  </Button>
                ) : null}
              </div>
            </div>
            {highlightText ? (
              <p className="font-mono text-[11px] bg-[var(--surface-window)] border border-[var(--border-subtle)] rounded px-2 py-1 text-[var(--text-primary)]">
                &ldquo;{highlightText}&rdquo;
              </p>
            ) : null}
          </div>
        ) : null}

        {citationAudit ? (
          <div className="mx-4 mt-2 rounded-[var(--radius-control)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] px-3 py-2 text-[11px] flex flex-wrap items-center gap-2">
            <Badge variant={citationAudit.is_export_ready ? "success" : "danger"}>
              {citationAudit.is_export_ready ? t("studio.exportReady") : t("studio.violationsFound")}
            </Badge>
            <span>{t("studio.citedCount", { count: citationAudit.valid_cited_source_ids.length })}</span>
            <span>{t("studio.unusedSources", { count: citationAudit.unutilized_source_ids.length })}</span>
          </div>
        ) : null}

        {/* Markdown Editor */}
        <div className="flex-1 p-4 flex flex-col min-h-0 gap-2">
          <Textarea
            value={editorText}
            onChange={(e) => setEditorText(e.target.value)}
            placeholder={t("studio.editorPlaceholder")}
            className="flex-1 min-h-60 font-mono text-xs leading-relaxed resize-none"
          />

          {/* Grounded Citation Chips */}
          {detectedTokens.length > 0 ? (
            <div className="rounded-[var(--radius-control)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] p-2 space-y-1.5">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-[11px] font-medium text-[var(--text-secondary)]">
                  {t("studio.citationsInSection")}
                </span>
                {detectedTokens.map((tok) => {
                  const src = sourceById.get(tok.sourceId);
                  return (
                    <button
                      key={tok.sourceId}
                      type="button"
                      onMouseEnter={() => setHoveredSourceId(tok.sourceId)}
                      onMouseLeave={() => setHoveredSourceId(null)}
                      onClick={() =>
                        setHoveredSourceId((prev) =>
                          prev === tok.sourceId ? null : tok.sourceId
                        )
                      }
                      className="cursor-pointer"
                    >
                      <Badge variant={tok.isValid ? "accent" : "danger"}>
                        {tok.isValid && src
                          ? `${src.authors[0]?.family || t("studio.sourceLabel")} (${src.publication_year || t("research.nd")})`
                          : t("studio.invalidToken", { raw: tok.raw })}
                      </Badge>
                    </button>
                  );
                })}
              </div>
              {hoveredSourceId && sourceById.get(hoveredSourceId) ? (
                <p className="text-[11px] text-[var(--text-secondary)] border-t border-[var(--border-subtle)] pt-1">
                  <strong>{sourceById.get(hoveredSourceId)?.title}</strong>{" "}
                  ({sourceById.get(hoveredSourceId)?.publication_year || t("research.nd")}) &middot;{" "}
                  {sourceById.get(hoveredSourceId)?.venue || t("studio.noVenue")} &middot;{" "}
                  <code className="font-mono">[@{hoveredSourceId}]</code>
                </p>
              ) : null}
            </div>
          ) : null}
        </div>
      </section>

      {/* RIGHT PANE: Agent Critique & Sources Drawer */}
      <aside className="lg:col-span-4 border-l aero-glass-panel flex flex-col min-h-0">
        <div className="p-2 border-b border-[var(--border-subtle)] flex items-center gap-1">
          {(
            [
              { id: "evaluator", label: t("studio.tabs.evaluator", { count: sortedIssues.length }) },
              {
                id: "maverick",
                label: t("studio.tabs.maverick", { count: latestMaverick?.suggestions?.length || 0 }),
              },
              { id: "sources", label: t("studio.tabs.sources", { count: sources.length }) },
            ] as const
          ).map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setDrawerTab(tab.id)}
              className={cn(
                "flex-1 px-2 py-1.5 text-xs font-medium rounded-[var(--radius-control)] cursor-pointer transition-colors",
                drawerTab === tab.id
                  ? "bg-[var(--accent-primary)] text-white"
                  : "text-[var(--text-secondary)] hover:bg-[var(--surface-toolbar)]"
              )}
            >
              {tab.label}
            </button>
          ))}
        </div>

        <div className="flex-1 overflow-y-auto p-3 space-y-2.5">
          {drawerTab === "evaluator" ? (
            !latestEvaluator ? (
              <Card className="p-4 text-xs text-[var(--text-muted)] text-center">
                {t("studio.noEvaluator")}
              </Card>
            ) : (
              <>
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-[var(--text-primary)]">
                    {t("studio.assessment")}
                  </span>
                  <Badge
                    variant={
                      latestEvaluator.overall_assessment === "ready"
                        ? "success"
                        : latestEvaluator.overall_assessment === "minor_revisions"
                        ? "warning"
                        : "danger"
                    }
                  >
                    {latestEvaluator.overall_assessment
                      ? t(`studio.assessmentLabels.${latestEvaluator.overall_assessment}`)
                      : ""}
                  </Badge>
                </div>
                {sortedIssues.length === 0 ? (
                  <Card className="p-3 text-xs text-[var(--status-success)] bg-[var(--status-success-bg)]">
                    {t("studio.noIssues")}
                  </Card>
                ) : (
                  sortedIssues.map((issue) => {
                    const checked = selectedIssueIds.includes(issue.id);
                    return (
                      <Card key={issue.id} className="p-3 space-y-1.5">
                        <div className="flex items-start gap-2">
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
                            className="mt-0.5 h-3.5 w-3.5 accent-[var(--accent-primary)]"
                          />
                          <div className="flex-1 min-w-0 space-y-1">
                            <div className="flex items-center gap-1.5 flex-wrap">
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
                              <Badge variant="neutral">
                                {t(`studio.categories.${issue.category}`)}
                              </Badge>
                            </div>
                            <p className="text-xs text-[var(--text-primary)]">
                              {issue.description}
                            </p>
                            <p className="text-[11px] text-[var(--text-muted)]">
                              {t("studio.fixLabel")} {issue.suggested_action}
                            </p>
                          </div>
                        </div>
                      </Card>
                    );
                  })
                )}
              </>
            )
          ) : drawerTab === "maverick" ? (
            !latestMaverick?.suggestions?.length ? (
              <Card className="p-4 text-xs text-[var(--text-muted)] text-center">
                {t("studio.noMaverick")}
              </Card>
            ) : (
              latestMaverick.suggestions.map((sugg) => {
                const checked = selectedSuggestionIds.includes(sugg.id);
                return (
                  <Card key={sugg.id} className="p-3 space-y-1.5">
                    <div className="flex items-start gap-2">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() =>
                          setSelectedSuggestionIds((prev) =>
                            prev.includes(sugg.id)
                              ? prev.filter((id) => id !== sugg.id)
                              : [...prev, sugg.id]
                          )
                        }
                        className="mt-0.5 h-3.5 w-3.5 accent-[var(--accent-primary)]"
                      />
                      <div className="flex-1 min-w-0 space-y-1">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <Badge variant="accent">
                            {t(`studio.angles.${sugg.angle_type}`)}
                          </Badge>
                          {sugg.requires_source_verification ? (
                            <Badge variant="warning">{t("studio.requiresVerification")}</Badge>
                          ) : null}
                        </div>
                        <p className="text-xs font-medium text-[var(--text-primary)]">
                          {sugg.summary}
                        </p>
                        <p className="text-[11px] text-[var(--text-secondary)]">
                          {sugg.rationale}
                        </p>
                      </div>
                    </div>
                  </Card>
                );
              })
            )
          ) : (
            sources.map((src) => (
              <Card key={src.id} className="p-3 space-y-1.5">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="text-xs font-semibold text-[var(--text-primary)] line-clamp-2">
                      {src.title}
                    </p>
                    <p className="text-[11px] text-[var(--text-muted)]">
                      {src.authors[0]?.family || t("common.unknown")} ({src.publication_year || t("research.nd")}) &middot;{" "}
                      {src.doi || src.verification_source}
                    </p>
                  </div>
                  <Button
                    variant="outline"
                    size="sm"
                    className="shrink-0 h-7 text-[11px]"
                    onClick={() => insertCitationToken(src.id)}
                  >
                    <BookOpen className="h-3 w-3" />
                    {t("studio.cite")}
                  </Button>
                </div>
              </Card>
            ))
          )}
        </div>

        {/* Telemetry Footer */}
        <div className="px-3 py-2 border-t border-[var(--border-subtle)] bg-[var(--surface-toolbar)] text-[11px] text-[var(--text-secondary)] flex flex-wrap items-center justify-between gap-2">
          <span>
            {t("studio.cycleFooter")} <strong>{activeSection?.current_cycle ?? 0} / {draft.max_revision_cycles}</strong>
          </span>
          <span>
            {t("studio.tokensFooter")} <strong>{(telemetry.prompt + telemetry.completion).toLocaleString()}</strong>
          </span>
          <span>
            {t("studio.costFooter")} <strong>${telemetry.cost.toFixed(5)}</strong>
          </span>
        </div>
      </aside>
    </div>
  );
}
