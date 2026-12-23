"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  ArrowDown,
  ArrowRight,
  ArrowUp,
  Loader2,
  PenTool,
  Plus,
  Save,
  Sparkles,
  Trash2,
} from "lucide-react";
import { Badge, Button, Card, Input, Select, Textarea } from "@/components/ui/primitives";
import { ThreePaneStudio } from "@/components/writing/ThreePaneStudio";
import { api, ApiError } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import type {
  CitationStyle,
  ProjectSourceRead,
  UniversityProfileRead,
  WritingDraftDetail,
  WritingDraftSummary,
  WritingMode,
} from "@/types/api";

interface WritingStudioTabProps {
  projectId: string;
  projectTitle: string;
  activeProfile: UniversityProfileRead | null;
  sources: ProjectSourceRead[];
  initialDraftId?: string | null;
  initialSectionId?: string | null;
  highlightText?: string | null;
  initialReviseGuidance?: string | null;
  onClearDiagnostic?: () => void;
  onGeneratePresentation?: (draftId: string) => void;
}

interface OutlineRowDraft {
  id?: string | null;
  heading: string;
  level: number;
  instructions: string;
  target_words: number;
  mapped_source_ids: string[];
}

const WRITING_MODE_IDS: WritingMode[] = [
  "coursework",
  "scientific_paper",
  "essay",
  "report",
  "general_assignment",
  "creative_writing",
];

export function WritingStudioTab({
  projectId,
  projectTitle,
  activeProfile,
  sources,
  initialDraftId,
  initialSectionId,
  highlightText,
  initialReviseGuidance,
  onClearDiagnostic,
  onGeneratePresentation,
}: WritingStudioTabProps) {
  const { t } = useI18n();
  const [drafts, setDrafts] = useState<WritingDraftSummary[]>([]);
  const [activeDraft, setActiveDraft] = useState<WritingDraftDetail | null>(null);
  const [viewMode, setViewMode] = useState<"outline" | "studio">(
    initialDraftId ? "studio" : "outline"
  );

  // New Draft form state
  const [newTitle, setNewTitle] = useState(
    `${projectTitle} ${t("writing.defaultDraftSuffix")}`
  );
  const [newMode, setNewMode] = useState<WritingMode>("coursework");
  const [newStyle, setNewStyle] = useState<CitationStyle>(
    activeProfile?.rules.citation_style && activeProfile.rules.citation_style !== "custom"
      ? activeProfile.rules.citation_style
      : "dstu-8302-2015"
  );
  const [newMaxCycles, setNewMaxCycles] = useState<number>(2);
  const [creating, setCreating] = useState(false);

  // Outline builder state
  const [outlineRows, setOutlineRows] = useState<OutlineRowDraft[]>([]);
  const [generatingOutline, setGeneratingOutline] = useState(false);
  const [savingOutline, setSavingOutline] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const syncOutlineFromDraft = (detail: WritingDraftDetail) => {
    setOutlineRows(
      detail.sections.map((s) => ({
        id: s.id,
        heading: s.heading,
        level: s.level,
        instructions: s.instructions || "",
        target_words: s.target_words || 400,
        mapped_source_ids: s.mapped_source_ids || [],
      }))
    );
  };

  const loadDrafts = useCallback(async () => {
    try {
      const list = await api.listDrafts(projectId);
      setDrafts(list);
      if (list.length > 0 && !activeDraft) {
        const targetId =
          initialDraftId && list.some((d) => d.id === initialDraftId)
            ? initialDraftId
            : list[0].id;
        const detail = await api.getDraft(targetId);
        setActiveDraft(detail);
        syncOutlineFromDraft(detail);
      }
    } catch (err) {
      setErrorMessage(err instanceof ApiError ? err.message : t("writing.messages.loadFailed"));
    }
  }, [projectId, activeDraft, initialDraftId, t]);

  useEffect(() => {
    let active = true;
    async function init() {
      if (active) {
        await loadDrafts();
      }
    }
    void init();
    return () => {
      active = false;
    };
  }, [loadDrafts]);

  const refreshActiveDraft = useCallback(async () => {
    if (!activeDraft) return;
    const detail = await api.getDraft(activeDraft.id);
    setActiveDraft(detail);
    syncOutlineFromDraft(detail);
    const list = await api.listDrafts(projectId);
    setDrafts(list);
  }, [activeDraft, projectId]);

  const handleSelectDraft = async (draftId: string) => {
    if (!draftId) {
      setActiveDraft(null);
      setOutlineRows([]);
      return;
    }
    setErrorMessage(null);
    const detail = await api.getDraft(draftId);
    setActiveDraft(detail);
    syncOutlineFromDraft(detail);
  };

  const handleCreateDraft = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newTitle.trim()) return;
    setCreating(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const created = await api.createDraft(projectId, {
        title: newTitle.trim(),
        writing_mode: newMode,
        citation_style: newStyle,
        max_revision_cycles: newMaxCycles,
      });
      setActiveDraft(created);
      syncOutlineFromDraft(created);
      setViewMode("outline");
      const list = await api.listDrafts(projectId);
      setDrafts(list);
      setStatusMessage(t("writing.messages.created", { title: created.title }));
    } catch (err) {
      setErrorMessage(err instanceof ApiError ? err.message : t("writing.messages.createFailed"));
    } finally {
      setCreating(false);
    }
  };

  const handleDeleteDraft = async () => {
    if (!activeDraft) return;
    if (!window.confirm(t("writing.messages.deleteConfirm", { title: activeDraft.title }))) {
      return;
    }
    setErrorMessage(null);
    try {
      await api.deleteDraft(activeDraft.id);
      const list = await api.listDrafts(projectId);
      setDrafts(list);
      if (list.length > 0) {
        const nextDetail = await api.getDraft(list[0].id);
        setActiveDraft(nextDetail);
        syncOutlineFromDraft(nextDetail);
      } else {
        setActiveDraft(null);
        setOutlineRows([]);
      }
      setStatusMessage(t("writing.messages.deleted"));
    } catch (err) {
      setErrorMessage(err instanceof ApiError ? err.message : t("writing.messages.deleteFailed"));
    }
  };

  const handleGenerateOutline = async () => {
    if (!activeDraft) return;
    setGeneratingOutline(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const updated = await api.generateOutline(activeDraft.id);
      setActiveDraft(updated);
      syncOutlineFromDraft(updated);
      setStatusMessage(
        t("writing.messages.generated", { count: updated.sections.length })
      );
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.message : t("writing.messages.generateFailed")
      );
    } finally {
      setGeneratingOutline(false);
    }
  };

  const handleSaveOutline = async () => {
    if (!activeDraft) return;
    setSavingOutline(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const updated = await api.updateOutline(activeDraft.id, {
        sections: outlineRows.map((r) => ({
          id: r.id || null,
          heading: r.heading.trim() || t("writing.untitledSection"),
          level: r.level,
          instructions: r.instructions.trim() || null,
          target_words: r.target_words,
          mapped_source_ids: r.mapped_source_ids,
        })),
      });
      setActiveDraft(updated);
      syncOutlineFromDraft(updated);
      const list = await api.listDrafts(projectId);
      setDrafts(list);
      setStatusMessage(t("writing.messages.outlineSaved"));
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.message : t("writing.messages.outlineSaveFailed")
      );
    } finally {
      setSavingOutline(false);
    }
  };

  const moveRow = (index: number, dir: -1 | 1) => {
    const target = index + dir;
    if (target < 0 || target >= outlineRows.length) return;
    const copy = [...outlineRows];
    const [item] = copy.splice(index, 1);
    copy.splice(target, 0, item);
    setOutlineRows(copy);
  };

  if (activeDraft && viewMode === "studio") {
    return (
      <ThreePaneStudio
        draft={activeDraft}
        sources={sources}
        initialSectionId={initialSectionId}
        highlightText={highlightText}
        initialReviseGuidance={initialReviseGuidance}
        onClearDiagnostic={onClearDiagnostic}
        onDraftChanged={refreshActiveDraft}
        onOpenOutlineBuilder={() => setViewMode("outline")}
        onGeneratePresentation={onGeneratePresentation}
      />
    );
  }

  return (
    <div className="p-6 max-w-6xl w-full mx-auto space-y-5 overflow-y-auto h-full">
      {/* Draft Switcher & New Draft Form */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <Card className="lg:col-span-5 p-4 space-y-3 bg-[var(--surface-panel)]">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <PenTool className="h-4 w-4 text-[var(--accent-primary)]" />
              <h2 className="text-sm font-semibold text-[var(--text-primary)]">
                {t("writing.activeDraft")}
              </h2>
            </div>
            {activeProfile ? (
              <Badge variant="success">{activeProfile.name}</Badge>
            ) : (
              <Badge variant="neutral">{t("writing.noProfile")}</Badge>
            )}
          </div>

          <div className="flex items-center gap-2">
            <Select
              className="flex-1 text-xs"
              value={activeDraft?.id || ""}
              onChange={(e) => void handleSelectDraft(e.target.value)}
              aria-label={t("writing.selectDraftAria")}
            >
              <option value="">{t("writing.selectDraftOption")}</option>
              {drafts.map((d) => (
                <option key={d.id} value={d.id}>
                  {t("writing.draftOptionSummary", {
                    title: d.title,
                    mode: t(`common.modes.${d.writing_mode}`),
                    count: d.section_count,
                  })}
                </option>
              ))}
            </Select>

            {activeDraft ? (
              <Button
                variant="ghost"
                size="icon"
                onClick={() => void handleDeleteDraft()}
                aria-label={t("writing.deleteDraftAria")}
                className="text-[var(--status-danger)] hover:bg-[var(--status-danger-bg)]"
              >
                <Trash2 className="h-4 w-4" />
              </Button>
            ) : null}
          </div>

          {activeDraft && activeDraft.sections.length > 0 ? (
            <Button
              className="w-full"
              onClick={() => setViewMode("studio")}
            >
              {t("writing.openStudio")}
              <ArrowRight className="h-4 w-4" />
            </Button>
          ) : null}
        </Card>

        <Card className="lg:col-span-7 p-4 bg-[var(--surface-panel)]">
          <form onSubmit={handleCreateDraft} className="space-y-3">
            <h2 className="text-sm font-semibold text-[var(--text-primary)]">
              {t("writing.createDraftTitle")}
            </h2>
            <div className="grid grid-cols-1 sm:grid-cols-12 gap-2.5">
              <div className="sm:col-span-5">
                <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                  {t("writing.draftTitleLabel")}
                </label>
                <Input
                  value={newTitle}
                  onChange={(e) => setNewTitle(e.target.value)}
                  placeholder={t("writing.draftTitlePlaceholder")}
                />
              </div>
              <div className="sm:col-span-3">
                <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                  {t("writing.writingModeLabel")}
                </label>
                <Select
                  className="w-full text-xs"
                  value={newMode}
                  onChange={(e) => setNewMode(e.target.value as WritingMode)}
                >
                  {WRITING_MODE_IDS.map((modeId) => (
                    <option key={modeId} value={modeId}>
                      {t(`common.modes.${modeId}`)}
                    </option>
                  ))}
                </Select>
              </div>
              <div className="sm:col-span-2">
                <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                  {t("writing.styleLabel")}
                </label>
                <Select
                  className="w-full text-xs"
                  value={newStyle}
                  onChange={(e) => setNewStyle(e.target.value as CitationStyle)}
                >
                  <option value="dstu-8302-2015">DSTU</option>
                  <option value="apa-7">APA 7</option>
                  <option value="mla">MLA 9</option>
                  <option value="chicago">Chicago</option>
                  <option value="harvard">Harvard</option>
                </Select>
              </div>
              <div className="sm:col-span-2">
                <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                  {t("writing.maxCyclesLabel")}
                </label>
                <Select
                  className="w-full text-xs"
                  value={String(newMaxCycles)}
                  onChange={(e) => setNewMaxCycles(Number(e.target.value))}
                >
                  <option value="0">0</option>
                  <option value="1">1</option>
                  <option value="2">2</option>
                </Select>
              </div>
            </div>
            <div className="flex justify-end">
              <Button type="submit" size="sm" disabled={creating || !newTitle.trim()}>
                <Plus className="h-3.5 w-3.5" />
                {creating ? t("writing.creating") : t("writing.createDraftButton")}
              </Button>
            </div>
          </form>
        </Card>
      </div>

      {statusMessage ? (
        <div className="rounded-[var(--radius-control)] border border-green-200 bg-[var(--status-success-bg)] px-4 py-2 text-xs text-[var(--status-success)]">
          {statusMessage}
        </div>
      ) : null}

      {errorMessage ? (
        <div className="rounded-[var(--radius-control)] border border-red-200 bg-[var(--status-danger-bg)] px-4 py-2 text-xs text-[var(--status-danger)]">
          {errorMessage}
        </div>
      ) : null}

      {/* Outline Builder */}
      {activeDraft ? (
        <Card className="p-4 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-base font-semibold text-[var(--text-primary)]">
                {t("writing.outlineBuilderTitle", { title: activeDraft.title })}
              </h3>
              <p className="text-xs text-[var(--text-muted)]">
                {t("writing.outlineBuilderSubtitle", { count: sources.length })}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="outline"
                size="sm"
                onClick={() =>
                  setOutlineRows((prev) => [
                    ...prev,
                    {
                      heading: t("writing.defaultSectionName", { index: prev.length + 1 }),
                      level: 1,
                      instructions: "",
                      target_words: 400,
                      mapped_source_ids: sources.slice(0, 2).map((s) => s.id),
                    },
                  ])
                }
              >
                <Plus className="h-3.5 w-3.5" />
                {t("writing.addSection")}
              </Button>
              <Button
                variant="secondary"
                size="sm"
                disabled={generatingOutline}
                onClick={() => void handleGenerateOutline()}
              >
                {generatingOutline ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Sparkles className="h-3.5 w-3.5" />
                )}
                {generatingOutline ? t("writing.generating") : t("writing.aiGenerateOutline")}
              </Button>
              <Button
                size="sm"
                disabled={savingOutline || outlineRows.length === 0}
                onClick={() => void handleSaveOutline()}
              >
                <Save className="h-3.5 w-3.5" />
                {savingOutline ? t("writing.saving") : t("writing.saveOutline")}
              </Button>
            </div>
          </div>

          {outlineRows.length === 0 ? (
            <div className="p-8 text-center border border-dashed border-[var(--border-strong)] rounded-[var(--radius-panel)] bg-[var(--surface-panel)]">
              <p className="text-xs text-[var(--text-secondary)]">
                {t("writing.emptyOutlineHint")}
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              {outlineRows.map((row, idx) => (
                <Card key={idx} className="p-3 bg-[var(--surface-panel)] space-y-2.5">
                  <div className="grid grid-cols-1 md:grid-cols-12 gap-2.5 items-center">
                    <div className="md:col-span-6">
                      <label className="block text-[10px] text-[var(--text-muted)] mb-0.5">
                        {t("writing.sectionHeadingLabel", { index: idx + 1 })}
                      </label>
                      <Input
                        value={row.heading}
                        onChange={(e) =>
                          setOutlineRows((prev) =>
                            prev.map((item, i) =>
                              i === idx ? { ...item, heading: e.target.value } : item
                            )
                          )
                        }
                      />
                    </div>
                    <div className="md:col-span-2">
                      <label className="block text-[10px] text-[var(--text-muted)] mb-0.5">
                        {t("writing.levelLabel")}
                      </label>
                      <Select
                        className="w-full text-xs"
                        value={String(row.level)}
                        onChange={(e) =>
                          setOutlineRows((prev) =>
                            prev.map((item, i) =>
                              i === idx ? { ...item, level: Number(e.target.value) } : item
                            )
                          )
                        }
                      >
                        <option value="1">{t("writing.levelH1")}</option>
                        <option value="2">{t("writing.levelH2")}</option>
                      </Select>
                    </div>
                    <div className="md:col-span-2">
                      <label className="block text-[10px] text-[var(--text-muted)] mb-0.5">
                        {t("writing.targetWordsLabel")}
                      </label>
                      <Input
                        type="number"
                        value={row.target_words}
                        onChange={(e) =>
                          setOutlineRows((prev) =>
                            prev.map((item, i) =>
                              i === idx
                                ? { ...item, target_words: Number(e.target.value) || 200 }
                                : item
                            )
                          )
                        }
                      />
                    </div>
                    <div className="md:col-span-2 flex items-end justify-end gap-1 pt-3">
                      <Button
                        variant="ghost"
                        size="icon"
                        disabled={idx === 0}
                        onClick={() => moveRow(idx, -1)}
                        aria-label={t("writing.moveUpAria")}
                      >
                        <ArrowUp className="h-3.5 w-3.5" />
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon"
                        disabled={idx === outlineRows.length - 1}
                        onClick={() => moveRow(idx, 1)}
                        aria-label={t("writing.moveDownAria")}
                      >
                        <ArrowDown className="h-3.5 w-3.5" />
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon"
                        onClick={() =>
                          setOutlineRows((prev) => prev.filter((_, i) => i !== idx))
                        }
                        aria-label={t("writing.removeSectionAria")}
                        className="text-[var(--status-danger)]"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </div>
                  </div>

                  <Textarea
                    rows={2}
                    value={row.instructions}
                    onChange={(e) =>
                      setOutlineRows((prev) =>
                        prev.map((item, i) =>
                          i === idx ? { ...item, instructions: e.target.value } : item
                        )
                      )
                    }
                    placeholder={t("writing.instructionsPlaceholder")}
                    className="bg-[var(--surface-window)] text-xs"
                  />

                  {sources.length > 0 ? (
                    <div className="flex flex-wrap items-center gap-2 pt-1">
                      <span className="text-[11px] font-medium text-[var(--text-secondary)]">
                        {t("writing.mappedSourcesLabel")}
                      </span>
                      {sources.map((src) => {
                        const checked = row.mapped_source_ids.includes(src.id);
                        return (
                          <label
                            key={src.id}
                            className="inline-flex items-center gap-1 text-[11px] bg-[var(--surface-window)] border border-[var(--border-subtle)] rounded px-2 py-0.5 cursor-pointer"
                          >
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() =>
                                setOutlineRows((prev) =>
                                  prev.map((item, i) => {
                                    if (i !== idx) return item;
                                    const nextIds = checked
                                      ? item.mapped_source_ids.filter((id) => id !== src.id)
                                      : [...item.mapped_source_ids, src.id];
                                    return { ...item, mapped_source_ids: nextIds };
                                  })
                                )
                              }
                              className="h-3 w-3 accent-[var(--accent-primary)]"
                            />
                            <span className="truncate max-w-44" title={src.title}>
                              {src.authors[0]?.family || src.title} ({src.publication_year || "n.d."})
                            </span>
                          </label>
                        );
                      })}
                    </div>
                  ) : null}
                </Card>
              ))}
            </div>
          )}
        </Card>
      ) : null}
    </div>
  );
}
