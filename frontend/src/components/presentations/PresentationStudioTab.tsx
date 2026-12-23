"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  CheckCircle2,
  Download,
  Loader2,
  Presentation as PresentationIcon,
  RefreshCw,
  Save,
  Sparkles,
  Trash2,
} from "lucide-react";
import {
  Badge,
  Button,
  Card,
  Dialog,
  Input,
  Select,
  ShimmerProgressBar,
  Textarea,
} from "@/components/ui/primitives";
import { api, ApiError } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import type {
  ChartType,
  ContentDensity,
  PresentationDetail,
  PresentationSlideRead,
  PresentationSummary,
  PresentationTheme,
  PresentationType,
  ProjectSourceRead,
  SlideLayoutType,
  WritingDraftSummary,
} from "@/types/api";

interface PresentationStudioTabProps {
  projectId: string;
  projectTitle: string;
  projectLanguage: string;
  sources: ProjectSourceRead[];
  hasAiProvider: boolean;
  initialDraftId?: string | null;
  initialOpenAiModal?: boolean;
  onClearTarget?: () => void;
}

const THEME_PREVIEWS: Record<
  PresentationTheme,
  { bg: string; surface: string; primary: string; accent: string; text: string }
> = {
  classic_navy: {
    bg: "#FFFFFF",
    surface: "#F1F5F9",
    primary: "#0F2A4A",
    accent: "#2563EB",
    text: "#0F172A",
  },
  clean_slate: {
    bg: "#F8FAFC",
    surface: "#FFFFFF",
    primary: "#1E293B",
    accent: "#0284C7",
    text: "#0F172A",
  },
  warm_ivory: {
    bg: "#FAF7F2",
    surface: "#FFFFFF",
    primary: "#442C1E",
    accent: "#B45309",
    text: "#292524",
  },
  modern_teal: {
    bg: "#FFFFFF",
    surface: "#F0FDFA",
    primary: "#134E4A",
    accent: "#0D9488",
    text: "#0F172A",
  },
};

export function PresentationStudioTab({
  projectId,
  projectTitle,
  projectLanguage,
  sources,
  hasAiProvider,
  initialDraftId,
  initialOpenAiModal,
  onClearTarget,
}: PresentationStudioTabProps) {
  const { t } = useI18n();
  const tRef = useRef(t);
  useEffect(() => {
    tRef.current = t;
  }, [t]);
  const [decks, setDecks] = useState<PresentationSummary[]>([]);
  const [drafts, setDrafts] = useState<WritingDraftSummary[]>([]);
  const [activeDeck, setActiveDeck] = useState<PresentationDetail | null>(null);
  const [selectedSlideId, setSelectedSlideId] = useState<string>("");
  const [viewMode, setViewMode] = useState<"setup" | "studio">(
    initialOpenAiModal ? "setup" : "setup"
  );
  const [aiModalOpen, setAiModalOpen] = useState<boolean>(Boolean(initialOpenAiModal));

  // Setup / Generator controls
  const [sourceDraftId, setSourceDraftId] = useState<string>(initialDraftId || "");
  const [genTitle, setGenTitle] = useState("");
  const [presType, setPresType] = useState<PresentationType>("coursework_defense");
  const [slideCount, setSlideCount] = useState<number>(10);
  const [density, setDensity] = useState<ContentDensity>("concise");
  const [deckLang, setDeckLang] = useState<"uk" | "en">(
    projectLanguage === "en" ? "en" : "uk"
  );
  const [theme, setTheme] = useState<PresentationTheme>("classic_navy");
  const [includeNotes, setIncludeNotes] = useState(true);
  const [includeCitations, setIncludeCitations] = useState(true);
  const [includeTablesCharts, setIncludeTablesCharts] = useState(true);
  const [customInstructions, setCustomInstructions] = useState("");
  const [generationStage, setGenerationStage] = useState<
    "analyzing" | "synthesizing" | "validating" | null
  >(null);

  // Active slide inline editor buffers
  const activeSlide: PresentationSlideRead | undefined = useMemo(
    () => activeDeck?.slides.find((s) => s.id === selectedSlideId) || activeDeck?.slides[0],
    [activeDeck, selectedSlideId]
  );
  const [editTitle, setEditTitle] = useState("");
  const [editLayout, setEditLayout] = useState<SlideLayoutType>("bullets");
  const [editSubtitle, setEditSubtitle] = useState("");
  const [editBulletsText, setEditBulletsText] = useState("");
  const [editLeftText, setEditLeftText] = useState("");
  const [editRightText, setEditRightText] = useState("");
  const [editTakeaway, setEditTakeaway] = useState("");
  const [editTableHeaders, setEditTableHeaders] = useState("");
  const [editTableRows, setEditTableRows] = useState("");
  const [editChartType, setEditChartType] = useState<ChartType>("column");
  const [editChartCategories, setEditChartCategories] = useState("");
  const [editChartSeriesJson, setEditChartSeriesJson] = useState("[]");
  const [editReferencesText, setEditReferencesText] = useState("");
  const [editNotes, setEditNotes] = useState("");
  const [regenInstruction, setRegenInstruction] = useState("");

  const [generating, setGenerating] = useState(false);
  const [savingSlide, setSavingSlide] = useState(false);
  const [regenerating, setRegenerating] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const hydrateSlideEditor = useCallback((slide: PresentationSlideRead | undefined) => {
    if (!slide) return;
    setEditTitle(slide.title);
    setEditLayout(slide.layout_type);
    setEditSubtitle(slide.content.subtitle || "");
    setEditBulletsText((slide.content.bullets || []).join("\n"));
    setEditLeftText((slide.content.left_column || []).join("\n"));
    setEditRightText((slide.content.right_column || []).join("\n"));
    setEditTakeaway(slide.content.takeaway_highlight || "");
    setEditTableHeaders((slide.content.table_headers || []).join(", "));
    setEditTableRows(
      (slide.content.table_rows || []).map((row) => row.join(" | ")).join("\n")
    );
    setEditChartType(slide.content.chart_type || "column");
    setEditChartCategories((slide.content.chart_categories || []).join(", "));
    setEditChartSeriesJson(JSON.stringify(slide.content.chart_series || []));
    setEditReferencesText((slide.content.references || []).join("\n"));
    setEditNotes(slide.speaker_notes || "");
  }, []);

  useEffect(() => {
    let active = true;
    async function init() {
      try {
        const [deckList, draftList] = await Promise.all([
          api.listPresentations(projectId),
          api.listDrafts(projectId),
        ]);
        if (!active) return;
        setDecks(deckList);
        setDrafts(draftList);
        if (initialDraftId && draftList.some((d) => d.id === initialDraftId)) {
          setSourceDraftId(initialDraftId);
        } else if (draftList.length > 0) {
          setSourceDraftId((prev) => prev || draftList[0].id);
        }
        if (deckList.length > 0) {
          const detail = await api.getPresentation(deckList[0].id);
          if (!active) return;
          setActiveDeck(detail);
          setSelectedSlideId(detail.slides[0]?.id || "");
          hydrateSlideEditor(detail.slides[0]);
          if (!initialOpenAiModal) {
            setViewMode("studio");
          }
        }
      } catch (err) {
        if (active) {
          setErrorMessage(
            err instanceof ApiError ? err.message : tRef.current("presentations.messages.loadFailed")
          );
        }
      }
    }
    void init();
    return () => {
      active = false;
    };
  }, [projectId, hydrateSlideEditor, initialDraftId, initialOpenAiModal]);

  const refreshActiveDeck = async (deckId: string, preferredSlideId?: string) => {
    const [detail, list] = await Promise.all([
      api.getPresentation(deckId),
      api.listPresentations(projectId),
    ]);
    setActiveDeck(detail);
    setDecks(list);
    const nextSlide =
      detail.slides.find((s) => s.id === (preferredSlideId || selectedSlideId)) ||
      detail.slides[0];
    setSelectedSlideId(nextSlide?.id || "");
    hydrateSlideEditor(nextSlide);
  };

  const handleSelectDeck = async (deckId: string) => {
    if (!deckId) return;
    setErrorMessage(null);
    const detail = await api.getPresentation(deckId);
    setActiveDeck(detail);
    setSelectedSlideId(detail.slides[0]?.id || "");
    hydrateSlideEditor(detail.slides[0]);
    setViewMode("studio");
  };

  const selectedDraftSummary = useMemo(
    () => drafts.find((d) => d.id === sourceDraftId) || null,
    [drafts, sourceDraftId]
  );

  const openAiPaperModal = () => {
    setErrorMessage(null);
    if (!sourceDraftId && drafts.length > 0) {
      const nonEmpty = drafts.find((d) => d.total_words > 0);
      setSourceDraftId((nonEmpty || drafts[0]).id);
    }
    setAiModalOpen(true);
  };

  const closeAiPaperModal = () => {
    setAiModalOpen(false);
    onClearTarget?.();
  };

  const runDeckGeneration = async (requirePaper: boolean) => {
    if (generating) return;
    if (requirePaper && !sourceDraftId) {
      setErrorMessage(t("presentations.noPapersYet"));
      return;
    }
    if (sourceDraftId && selectedDraftSummary && selectedDraftSummary.total_words === 0) {
      setErrorMessage(t("presentations.emptyDraftWarning"));
      return;
    }

    setGenerating(true);
    setGenerationStage("analyzing");
    setErrorMessage(null);
    setStatusMessage(null);

    const t1 = window.setTimeout(() => setGenerationStage("synthesizing"), 1400);
    const t2 = window.setTimeout(() => setGenerationStage("validating"), 4200);

    try {
      const sharedPayload = {
        title: genTitle.trim() || null,
        presentation_type: presType,
        language: deckLang,
        theme,
        content_density: density,
        target_slide_count: slideCount,
        include_speaker_notes: includeNotes,
        include_citations: includeCitations,
        include_tables_and_charts: includeTablesCharts,
        custom_instructions: customInstructions.trim() || null,
      };
      const created = sourceDraftId
        ? await api.generatePresentationFromPaper(projectId, {
            ...sharedPayload,
            draft_id: sourceDraftId,
          })
        : await api.generatePresentation(projectId, {
            ...sharedPayload,
            draft_id: null,
          });
      setActiveDeck(created);
      setSelectedSlideId(created.slides[0]?.id || "");
      hydrateSlideEditor(created.slides[0]);
      setDecks(await api.listPresentations(projectId));
      setViewMode("studio");
      setAiModalOpen(false);
      onClearTarget?.();
      setStatusMessage(
        sourceDraftId && selectedDraftSummary
          ? t("presentations.messages.generatedFromPaper", {
              count: created.slides.length,
              title: selectedDraftSummary.title,
              model: created.model_used || "AI",
            })
          : t("presentations.messages.generated", {
              count: created.slides.length,
              model: created.model_used || "AI",
            })
      );
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.message : t("presentations.messages.generateFailed")
      );
    } finally {
      window.clearTimeout(t1);
      window.clearTimeout(t2);
      setGenerationStage(null);
      setGenerating(false);
    }
  };

  const handleThemeSwitch = async (nextTheme: PresentationTheme) => {
    setTheme(nextTheme);
    if (!activeDeck) return;
    try {
      const updated = await api.updatePresentation(activeDeck.id, { theme: nextTheme });
      setActiveDeck(updated);
      setStatusMessage(t("presentations.messages.themeUpdated"));
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.message : t("presentations.messages.generateFailed")
      );
    }
  };

  const handleSaveSlide = async () => {
    if (!activeDeck || !activeSlide) return;
    setSavingSlide(true);
    setErrorMessage(null);
    try {
      let parsedSeries = activeSlide.content.chart_series || [];
      try {
        const candidate = JSON.parse(editChartSeriesJson || "[]");
        if (Array.isArray(candidate)) parsedSeries = candidate;
      } catch {
        // retain prior series if malformed JSON
      }

      const updated = await api.updateSlide(activeSlide.id, {
        title: editTitle.trim() || activeSlide.title,
        layout_type: editLayout,
        speaker_notes: editNotes,
        content: {
          subtitle: editSubtitle.trim() || null,
          bullets: editBulletsText.split("\n").map((s) => s.trim()).filter(Boolean),
          left_column: editLeftText.split("\n").map((s) => s.trim()).filter(Boolean),
          right_column: editRightText.split("\n").map((s) => s.trim()).filter(Boolean),
          table_headers: editTableHeaders.split(",").map((s) => s.trim()).filter(Boolean),
          table_rows: editTableRows
            .split("\n")
            .map((r) => r.trim())
            .filter(Boolean)
            .map((r) => r.split("|").map((c) => c.trim())),
          chart_type: editChartType,
          chart_categories: editChartCategories.split(",").map((s) => s.trim()).filter(Boolean),
          chart_series: parsedSeries,
          takeaway_highlight: editTakeaway.trim() || null,
          references: editReferencesText.split("\n").map((s) => s.trim()).filter(Boolean),
        },
      });
      await refreshActiveDeck(activeDeck.id, updated.id);
      setStatusMessage(t("presentations.messages.slideSaved"));
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.message : t("presentations.messages.loadFailed")
      );
    } finally {
      setSavingSlide(false);
    }
  };

  const handleAddSlide = async () => {
    if (!activeDeck) return;
    setErrorMessage(null);
    try {
      const added = await api.createSlide(activeDeck.id, {
        title: t("presentations.defaultNewSlideTitle", { index: activeDeck.slides.length + 1 }),
        layout_type: "bullets",
        content: {
          bullets: [""],
          left_column: [],
          right_column: [],
          table_headers: [],
          table_rows: [],
          chart_categories: [],
          chart_series: [],
          references: [],
        },
        speaker_notes: "",
      });
      await refreshActiveDeck(activeDeck.id, added.id);
      setStatusMessage(t("presentations.messages.slideAdded"));
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.message : t("presentations.messages.loadFailed")
      );
    }
  };

  const handleMoveSlide = async (idx: number, dir: -1 | 1) => {
    if (!activeDeck) return;
    const target = idx + dir;
    if (target < 0 || target >= activeDeck.slides.length) return;
    const ids = activeDeck.slides.map((s) => s.id);
    const [moved] = ids.splice(idx, 1);
    ids.splice(target, 0, moved);
    const updated = await api.reorderSlides(activeDeck.id, ids);
    setActiveDeck(updated);
  };

  const handleDeleteSlide = async (slideId: string) => {
    if (!activeDeck) return;
    await api.deleteSlide(slideId);
    await refreshActiveDeck(activeDeck.id);
    setStatusMessage(t("presentations.messages.slideDeleted"));
  };

  const handleRegenerateSlide = async () => {
    if (!activeDeck || !activeSlide || !regenInstruction.trim()) return;
    setRegenerating(true);
    setErrorMessage(null);
    try {
      const updated = await api.regenerateSlide(activeSlide.id, regenInstruction.trim());
      setRegenInstruction("");
      await refreshActiveDeck(activeDeck.id, updated.id);
      setStatusMessage(t("presentations.messages.slideRegenerated"));
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.message : t("presentations.messages.generateFailed")
      );
    } finally {
      setRegenerating(false);
    }
  };

  const handleExportPptx = async () => {
    if (!activeDeck) return;
    setExporting(true);
    setErrorMessage(null);
    try {
      const { blob, filename } = await api.exportPptx(activeDeck.id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      setStatusMessage(t("presentations.messages.exported", { filename }));
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.message : t("presentations.messages.exportFailed")
      );
    } finally {
      setExporting(false);
    }
  };

  const handleDeleteDeck = async () => {
    if (!activeDeck) return;
    if (!window.confirm(t("presentations.deleteDeckConfirm", { title: activeDeck.title }))) {
      return;
    }
    await api.deletePresentation(activeDeck.id);
    const remaining = await api.listPresentations(projectId);
    setDecks(remaining);
    if (remaining.length > 0) {
      const detail = await api.getPresentation(remaining[0].id);
      setActiveDeck(detail);
      setSelectedSlideId(detail.slides[0]?.id || "");
      hydrateSlideEditor(detail.slides[0]);
    } else {
      setActiveDeck(null);
      setSelectedSlideId("");
      setViewMode("setup");
    }
  };

  const activePalette = THEME_PREVIEWS[activeDeck?.theme || theme];
  const sourceById = useMemo(() => new Map(sources.map((s) => [s.id, s])), [sources]);

  const isSelectedDraftEmpty = Boolean(
    sourceDraftId && selectedDraftSummary && selectedDraftSummary.total_words === 0
  );

  const renderGeneratorForm = (requirePaper: boolean) => {
    const submitBlocked =
      generating ||
      !hasAiProvider ||
      (requirePaper && (!sourceDraftId || drafts.length === 0)) ||
      isSelectedDraftEmpty;

    return (
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void runDeckGeneration(requirePaper);
        }}
        className="space-y-4"
      >
        {!hasAiProvider ? (
          <div className="rounded-[var(--radius-control)] border border-amber-200 bg-[var(--status-warning-bg)] px-3 py-2 text-xs text-amber-900 flex flex-wrap items-center justify-between gap-2">
            <span>{t("presentations.noAiProviderWarning")}</span>
            <Link
              href="/settings"
              className="font-semibold underline text-[var(--accent-primary)]"
            >
              {t("presentations.configureAiLink")}
            </Link>
          </div>
        ) : null}

        {requirePaper && drafts.length === 0 ? (
          <div className="rounded-[var(--radius-control)] border border-amber-200 bg-[var(--status-warning-bg)] px-3 py-2 text-xs text-amber-900">
            {t("presentations.noPapersYet")}
          </div>
        ) : null}

        {isSelectedDraftEmpty ? (
          <div className="rounded-[var(--radius-control)] border border-amber-200 bg-[var(--status-warning-bg)] px-3 py-2 text-xs text-amber-900">
            {t("presentations.emptyDraftWarning")}
          </div>
        ) : null}

        <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
          <div className="md:col-span-4">
            <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
              {requirePaper
                ? t("presentations.selectPaperLabel")
                : t("presentations.draftSourceLabel")}
            </label>
            <Select
              className="w-full text-xs"
              value={sourceDraftId}
              onChange={(e) => setSourceDraftId(e.target.value)}
            >
              {!requirePaper ? (
                <option value="">{t("presentations.projectDocsFallback")}</option>
              ) : null}
              {drafts.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.title} (
                  {t("presentations.paperOptionMeta", {
                    sections: d.section_count,
                    words: d.total_words,
                  })}
                  )
                </option>
              ))}
            </Select>
          </div>
          <div className="md:col-span-4">
            <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
              {t("presentations.deckTitleLabel")}
            </label>
            <Input
              value={genTitle}
              onChange={(e) => setGenTitle(e.target.value)}
              placeholder={`${projectTitle} — ${t("presentations.deckTitlePlaceholder")}`}
            />
          </div>
          <div className="md:col-span-4">
            <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
              {t("presentations.typeLabel")}
            </label>
            <Select
              className="w-full text-xs"
              value={presType}
              onChange={(e) => setPresType(e.target.value as PresentationType)}
            >
              {(
                [
                  "coursework_defense",
                  "seminar",
                  "lecture",
                  "research_presentation",
                  "general",
                ] as const
              ).map((tp) => (
                <option key={tp} value={tp}>
                  {t(`presentations.types.${tp}`)}
                </option>
              ))}
            </Select>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-12 gap-4 items-center">
          <div className="md:col-span-4">
            <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
              {t("presentations.slideCountLabel", { count: slideCount })}
            </label>
            <input
              type="range"
              min={6}
              max={20}
              value={slideCount}
              onChange={(e) => setSlideCount(Number(e.target.value))}
              className="w-full accent-[var(--accent-primary)]"
            />
          </div>

          <div className="md:col-span-4 space-y-1">
            <span className="block text-xs font-medium text-[var(--text-secondary)]">
              {t("presentations.densityLabel")}
            </span>
            <div className="flex gap-3 text-xs text-[var(--text-primary)]">
              {(["concise", "balanced"] as const).map((d) => (
                <label key={d} className="inline-flex items-center gap-1.5 cursor-pointer">
                  <input
                    type="radio"
                    name={requirePaper ? "modal-density" : "setup-density"}
                    checked={density === d}
                    onChange={() => setDensity(d)}
                    className="accent-[var(--accent-primary)]"
                  />
                  {t(`presentations.densities.${d}`)}
                </label>
              ))}
            </div>
          </div>

          <div className="md:col-span-4">
            <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
              {t("presentations.languageLabel")}
            </label>
            <Select
              className="w-full text-xs"
              value={deckLang}
              onChange={(e) => setDeckLang(e.target.value as "uk" | "en")}
            >
              <option value="uk">Українська (uk)</option>
              <option value="en">English (en)</option>
            </Select>
          </div>
        </div>

        {/* Theme Swatches */}
        <div className="space-y-1.5">
          <span className="block text-xs font-medium text-[var(--text-secondary)]">
            {t("presentations.themeLabel")}
          </span>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
            {(Object.keys(THEME_PREVIEWS) as PresentationTheme[]).map((themeId) => {
              const sw = THEME_PREVIEWS[themeId];
              const active = theme === themeId;
              return (
                <button
                  key={themeId}
                  type="button"
                  onClick={() => setTheme(themeId)}
                  className={cn(
                    "p-2.5 rounded-[var(--radius-control)] border text-left cursor-pointer transition-all flex items-center gap-2",
                    active
                      ? "border-[var(--accent-primary)] ring-2 ring-[var(--accent-glow)] bg-[var(--surface-window)]"
                      : "border-[var(--border-subtle)] bg-[var(--surface-window)]"
                  )}
                >
                  <span
                    className="h-5 w-5 rounded border border-[var(--border-subtle)] shrink-0"
                    style={{ backgroundColor: sw.primary }}
                  />
                  <span className="text-xs font-medium text-[var(--text-primary)] truncate">
                    {t(`presentations.themes.${themeId}`)}
                  </span>
                </button>
              );
            })}
          </div>
        </div>

        {/* Custom Focus Instructions */}
        <div>
          <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
            {t("presentations.customInstructionsLabel")}
          </label>
          <Textarea
            rows={2}
            value={customInstructions}
            onChange={(e) => setCustomInstructions(e.target.value)}
            placeholder={t("presentations.customInstructionsPlaceholder")}
            className="text-xs"
          />
        </div>

        {generating && generationStage ? (
          <div className="rounded-[var(--radius-control)] border border-blue-200 bg-[var(--surface-panel)] px-3 py-2.5 text-xs text-[var(--accent-primary)] space-y-1.5">
            <div className="flex items-center gap-2">
              <Loader2 className="h-3.5 w-3.5 animate-spin shrink-0" />
              <span className="font-medium">{t(`presentations.stages.${generationStage}`)}</span>
            </div>
            <ShimmerProgressBar indeterminate className="h-2" />
          </div>
        ) : null}

        {/* Feature Toggles + Submit */}
        <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-[var(--border-subtle)]">
          <div className="flex flex-wrap items-center gap-4 text-xs text-[var(--text-secondary)]">
            <label className="inline-flex items-center gap-1.5 cursor-pointer">
              <input
                type="checkbox"
                checked={includeNotes}
                onChange={(e) => setIncludeNotes(e.target.checked)}
                className="accent-[var(--accent-primary)]"
              />
              {t("presentations.toggles.speakerNotes")}
            </label>
            <label className="inline-flex items-center gap-1.5 cursor-pointer">
              <input
                type="checkbox"
                checked={includeCitations}
                onChange={(e) => setIncludeCitations(e.target.checked)}
                className="accent-[var(--accent-primary)]"
              />
              {t("presentations.toggles.citations")}
            </label>
            <label className="inline-flex items-center gap-1.5 cursor-pointer">
              <input
                type="checkbox"
                checked={includeTablesCharts}
                onChange={(e) => setIncludeTablesCharts(e.target.checked)}
                className="accent-[var(--accent-primary)]"
              />
              {t("presentations.toggles.tablesCharts")}
            </label>
          </div>

          <div className="flex items-center gap-2">
            {requirePaper ? (
              <Button variant="outline" size="sm" onClick={closeAiPaperModal} disabled={generating}>
                {t("common.cancel")}
              </Button>
            ) : null}
            <Button type="submit" disabled={submitBlocked}>
              {generating ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Sparkles className="h-4 w-4" />
              )}
              {generating ? t("presentations.generating") : t("presentations.generateDeck")}
            </Button>
          </div>
        </div>
      </form>
    );
  };

  const aiPaperDialog = (
    <Dialog
      open={aiModalOpen}
      onClose={closeAiPaperModal}
      title={t("presentations.aiModalTitle")}
      description={t("presentations.aiModalSubtitle")}
      maxWidthClass="max-w-3xl"
    >
      <div className="space-y-3">
        {errorMessage ? (
          <div className="rounded-[var(--radius-control)] border border-red-200 bg-[var(--status-danger-bg)] px-3 py-2 text-xs text-[var(--status-danger)]">
            {errorMessage}
          </div>
        ) : null}
        {renderGeneratorForm(true)}
      </div>
    </Dialog>
  );

  if (viewMode === "setup" || !activeDeck) {
    return (
      <div className="p-6 max-w-5xl w-full mx-auto space-y-5 overflow-y-auto h-full">
        {aiPaperDialog}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold text-[var(--text-primary)] flex items-center gap-2">
              <PresentationIcon className="h-5 w-5 text-[var(--accent-primary)]" />
              {t("presentations.title")}
            </h2>
            <p className="text-xs text-[var(--text-secondary)] mt-0.5">
              {t("presentations.subtitle")}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button size="sm" onClick={openAiPaperModal}>
              <Sparkles className="h-3.5 w-3.5" />
              {t("presentations.generateFromPaperBtn")}
            </Button>
            {decks.length > 0 ? (
              <>
                <Select
                  className="h-8 text-xs"
                  aria-label={t("presentations.deckSelectAria")}
                  value={activeDeck?.id || ""}
                  onChange={(e) => void handleSelectDeck(e.target.value)}
                >
                  {decks.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.title} ({d.slide_count})
                    </option>
                  ))}
                </Select>
                {activeDeck ? (
                  <Button size="sm" variant="secondary" onClick={() => setViewMode("studio")}>
                    {t("presentations.openWorkspace")}
                  </Button>
                ) : null}
              </>
            ) : null}
          </div>
        </div>

        <Card className="p-5 bg-[var(--surface-panel)] space-y-4">
          {renderGeneratorForm(false)}
        </Card>

        {errorMessage ? (
          <div className="rounded-[var(--radius-control)] border border-red-200 bg-[var(--status-danger-bg)] px-4 py-2 text-xs text-[var(--status-danger)]">
            {errorMessage}
          </div>
        ) : null}

        {decks.length === 0 ? (
          <Card className="p-6 text-center text-xs text-[var(--text-muted)]">
            {t("presentations.emptyDecks")}
          </Card>
        ) : null}
      </div>
    );
  }

  const totalTokens = (activeDeck.prompt_tokens || 0) + (activeDeck.completion_tokens || 0);

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 h-full min-h-0">
      {aiPaperDialog}
      {/* LEFT RAIL: Slide Sorter */}
      <aside className="lg:col-span-3 border-r aero-glass-panel flex flex-col min-h-0">
        <div className="p-3 border-b border-[var(--border-subtle)] space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-1">
            <Button variant="ghost" size="sm" onClick={() => setViewMode("setup")}>
              {t("presentations.backToSetup")}
            </Button>
            <div className="flex items-center gap-1">
              <Button size="sm" variant="secondary" onClick={openAiPaperModal}>
                <Sparkles className="h-3.5 w-3.5" />
                {t("presentations.generateFromPaperBtn")}
              </Button>
              <Button size="sm" variant="outline" onClick={() => void handleAddSlide()}>
                {t("presentations.addSlide")}
              </Button>
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            <Select
              className="flex-1 h-8 text-xs"
              aria-label={t("presentations.deckSelectAria")}
              value={activeDeck.id}
              onChange={(e) => void handleSelectDeck(e.target.value)}
            >
              {decks.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.title} ({d.slide_count})
                </option>
              ))}
            </Select>
            <Button
              variant="ghost"
              size="icon"
              onClick={() => void handleDeleteDeck()}
              className="text-[var(--status-danger)] shrink-0"
              aria-label="Delete deck"
            >
              <Trash2 className="h-3.5 w-3.5" />
            </Button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-2 space-y-1.5">
          {activeDeck.slides.map((sl, idx) => {
            const isSel = sl.id === activeSlide?.id;
            return (
              <div
                key={sl.id}
                className={cn(
                  "rounded-[var(--radius-control)] border p-2 transition-colors",
                  isSel
                    ? "bg-[var(--surface-window)] border-[var(--accent-primary)] shadow-[var(--shadow-subtle)]"
                    : "bg-transparent border-transparent hover:bg-[var(--surface-toolbar)]"
                )}
              >
                <div className="flex items-start justify-between gap-1.5">
                  <button
                    type="button"
                    onClick={() => {
                      setSelectedSlideId(sl.id);
                      hydrateSlideEditor(sl);
                    }}
                    className="flex-1 text-left cursor-pointer min-w-0"
                  >
                    <p className="text-xs font-medium text-[var(--text-primary)] line-clamp-2">
                      {sl.slide_order}. {sl.title}
                    </p>
                    <div className="mt-1 flex items-center gap-1.5 flex-wrap">
                      <Badge variant="neutral" className="text-[10px]">
                        {t(`presentations.layouts.${sl.layout_type}`)}
                      </Badge>
                      {sl.warnings.length > 0 ? (
                        <Badge variant="warning" className="text-[10px]">
                          ! {sl.warnings.length}
                        </Badge>
                      ) : null}
                    </div>
                  </button>
                  <div className="flex flex-col gap-0.5 shrink-0">
                    <button
                      type="button"
                      disabled={idx === 0}
                      onClick={() => void handleMoveSlide(idx, -1)}
                      aria-label={t("presentations.moveUp")}
                      className="p-0.5 text-[var(--text-muted)] hover:text-[var(--text-primary)] disabled:opacity-30 cursor-pointer"
                    >
                      <ArrowUp className="h-3 w-3" />
                    </button>
                    <button
                      type="button"
                      disabled={idx === activeDeck.slides.length - 1}
                      onClick={() => void handleMoveSlide(idx, 1)}
                      aria-label={t("presentations.moveDown")}
                      className="p-0.5 text-[var(--text-muted)] hover:text-[var(--text-primary)] disabled:opacity-30 cursor-pointer"
                    >
                      <ArrowDown className="h-3 w-3" />
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDeleteSlide(sl.id)}
                      aria-label={t("presentations.deleteSlide")}
                      className="p-0.5 text-[var(--status-danger)] cursor-pointer"
                    >
                      <Trash2 className="h-3 w-3" />
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </aside>

      {/* CENTER CANVAS: 16:9 Live Preview & Inline Slide Editor */}
      <section className="lg:col-span-5 border-r border-[var(--border-subtle)] bg-[var(--surface-window)] flex flex-col min-h-0 overflow-y-auto p-4 space-y-4">
        {statusMessage ? (
          <div className="rounded-[var(--radius-control)] border border-green-200 bg-[var(--status-success-bg)] px-3 py-1.5 text-xs text-[var(--status-success)] flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5">
              <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
              <span>{statusMessage}</span>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              {totalTokens > 0 ? (
                <Badge variant="neutral" className="text-[10px]">
                  {t("presentations.telemetryLabel", {
                    tokens: totalTokens,
                    cost: (activeDeck.estimated_cost_usd || 0).toFixed(4),
                  })}
                </Badge>
              ) : null}
              {activeDeck.was_condensed ? (
                <Badge variant="accent" className="text-[10px]">
                  {t("presentations.condensedBadge")}
                </Badge>
              ) : null}
              {activeDeck.flagged_source_ids && activeDeck.flagged_source_ids.length > 0 ? (
                <Badge variant="warning" className="text-[10px]">
                  {t("presentations.flaggedSourcesBadge", {
                    count: activeDeck.flagged_source_ids.length,
                  })}
                </Badge>
              ) : null}
            </div>
          </div>
        ) : null}

        {errorMessage ? (
          <div className="rounded-[var(--radius-control)] border border-red-200 bg-[var(--status-danger-bg)] px-3 py-1.5 text-xs text-[var(--status-danger)] flex items-center gap-1.5">
            <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
            <span>{errorMessage}</span>
          </div>
        ) : null}

        {/* 16:9 Live Preview */}
        {activeSlide ? (
          <div
            className="w-full aspect-video rounded-[var(--radius-panel)] border border-[var(--border-strong)] shadow-[var(--shadow-subtle)] p-6 flex flex-col justify-between overflow-hidden"
            style={{
              backgroundColor:
                editLayout === "title" && activeSlide.slide_order === 1
                  ? activePalette.primary
                  : activePalette.bg,
              color:
                editLayout === "title" && activeSlide.slide_order === 1
                  ? "#FFFFFF"
                  : activePalette.text,
            }}
          >
            {editLayout === "title" && activeSlide.slide_order === 1 ? (
              <div className="my-auto space-y-2">
                <div
                  className="h-1 w-14 rounded"
                  style={{ backgroundColor: activePalette.accent }}
                />
                <h3 className="text-xl font-bold leading-snug">{editTitle}</h3>
                {editSubtitle ? <p className="text-sm opacity-85">{editSubtitle}</p> : null}
              </div>
            ) : (
              <>
                <div className="space-y-1">
                  <div
                    className="h-1 w-full rounded"
                    style={{ backgroundColor: activePalette.accent }}
                  />
                  <h3
                    className="text-base font-bold pt-1"
                    style={{ color: activePalette.primary }}
                  >
                    {editTitle}
                  </h3>
                </div>

                <div className="flex-1 py-2 overflow-hidden text-xs">
                  {editLayout === "two_column" ? (
                    <div className="grid grid-cols-2 gap-3 h-full">
                      <div
                        className="p-2.5 rounded border"
                        style={{
                          backgroundColor: activePalette.surface,
                          borderColor: activePalette.accent,
                        }}
                      >
                        <ul className="list-disc pl-4 space-y-1">
                          {editLeftText
                            .split("\n")
                            .filter(Boolean)
                            .map((item, idx) => (
                              <li key={idx}>{item}</li>
                            ))}
                        </ul>
                      </div>
                      <div
                        className="p-2.5 rounded border"
                        style={{
                          backgroundColor: activePalette.surface,
                          borderColor: activePalette.accent,
                        }}
                      >
                        <ul className="list-disc pl-4 space-y-1">
                          {editRightText
                            .split("\n")
                            .filter(Boolean)
                            .map((item, idx) => (
                              <li key={idx}>{item}</li>
                            ))}
                        </ul>
                      </div>
                    </div>
                  ) : editLayout === "key_takeaway" ? (
                    <div
                      className="h-full flex items-center justify-center rounded border p-4 text-center font-semibold text-sm"
                      style={{
                        backgroundColor: activePalette.surface,
                        borderColor: activePalette.accent,
                        color: activePalette.primary,
                      }}
                    >
                      {editTakeaway || editTitle}
                    </div>
                  ) : editLayout === "table" ? (
                    <div className="overflow-auto max-h-36">
                      <table className="w-full text-[11px] border-collapse">
                        <thead>
                          <tr style={{ backgroundColor: activePalette.primary, color: "#fff" }}>
                            {editTableHeaders
                              .split(",")
                              .filter(Boolean)
                              .map((h, i) => (
                                <th key={i} className="px-2 py-1 text-left">
                                  {h.trim()}
                                </th>
                              ))}
                          </tr>
                        </thead>
                        <tbody>
                          {editTableRows
                            .split("\n")
                            .filter(Boolean)
                            .map((r, rIdx) => (
                              <tr
                                key={rIdx}
                                style={{
                                  backgroundColor:
                                    rIdx % 2 === 0 ? activePalette.surface : activePalette.bg,
                                }}
                              >
                                {r.split("|").map((cell, cIdx) => (
                                  <td key={cIdx} className="px-2 py-1 border-t border-black/10">
                                    {cell.trim()}
                                  </td>
                                ))}
                              </tr>
                            ))}
                        </tbody>
                      </table>
                    </div>
                  ) : (
                    <ul className="list-disc pl-5 space-y-1.5">
                      {(editLayout === "references"
                        ? editReferencesText.split("\n").filter(Boolean)
                        : editBulletsText.split("\n").filter(Boolean)
                      ).map((b, i) => (
                        <li key={i}>{b}</li>
                      ))}
                    </ul>
                  )}
                </div>

                <div className="flex items-center justify-between text-[10px] opacity-60 pt-1 border-t border-black/10">
                  <span className="truncate">{activeDeck.title}</span>
                  <span>{activeSlide.slide_order}</span>
                </div>
              </>
            )}
          </div>
        ) : null}

        {/* Inline Slide Fields Editor */}
        {activeSlide ? (
          <Card className="p-4 bg-[var(--surface-panel)] space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-12 gap-2.5">
              <div className="sm:col-span-8">
                <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                  {t("presentations.slideTitleLabel")}
                </label>
                <Input
                  value={editTitle}
                  onChange={(e) => setEditTitle(e.target.value)}
                  className="h-8 text-xs"
                />
              </div>
              <div className="sm:col-span-4">
                <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                  {t("presentations.layoutLabel")}
                </label>
                <Select
                  className="w-full h-8 text-xs"
                  value={editLayout}
                  onChange={(e) => setEditLayout(e.target.value as SlideLayoutType)}
                >
                  {(
                    [
                      "title",
                      "agenda",
                      "bullets",
                      "two_column",
                      "table",
                      "chart",
                      "key_takeaway",
                      "references",
                    ] as const
                  ).map((lay) => (
                    <option key={lay} value={lay}>
                      {t(`presentations.layouts.${lay}`)}
                    </option>
                  ))}
                </Select>
              </div>
            </div>

            {editLayout === "title" ? (
              <div>
                <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                  {t("presentations.subtitleField")}
                </label>
                <Input
                  value={editSubtitle}
                  onChange={(e) => setEditSubtitle(e.target.value)}
                  className="h-8 text-xs"
                />
              </div>
            ) : editLayout === "two_column" ? (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <div>
                  <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                    {t("presentations.leftColField")}
                  </label>
                  <Textarea
                    rows={4}
                    value={editLeftText}
                    onChange={(e) => setEditLeftText(e.target.value)}
                    className="text-xs"
                  />
                </div>
                <div>
                  <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                    {t("presentations.rightColField")}
                  </label>
                  <Textarea
                    rows={4}
                    value={editRightText}
                    onChange={(e) => setEditRightText(e.target.value)}
                    className="text-xs"
                  />
                </div>
              </div>
            ) : editLayout === "key_takeaway" ? (
              <div>
                <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                  {t("presentations.takeawayField")}
                </label>
                <Textarea
                  rows={3}
                  value={editTakeaway}
                  onChange={(e) => setEditTakeaway(e.target.value)}
                  className="text-xs"
                />
              </div>
            ) : editLayout === "table" ? (
              <div className="space-y-2">
                <div>
                  <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                    {t("presentations.tableHeadersField")}
                  </label>
                  <Input
                    value={editTableHeaders}
                    onChange={(e) => setEditTableHeaders(e.target.value)}
                    className="h-8 text-xs"
                  />
                </div>
                <div>
                  <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                    {t("presentations.tableRowsField")}
                  </label>
                  <Textarea
                    rows={4}
                    value={editTableRows}
                    onChange={(e) => setEditTableRows(e.target.value)}
                    className="text-xs font-mono"
                  />
                </div>
              </div>
            ) : editLayout === "chart" ? (
              <div className="space-y-2">
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                      {t("presentations.chartTypeField")}
                    </label>
                    <Select
                      className="w-full h-8 text-xs"
                      value={editChartType}
                      onChange={(e) => setEditChartType(e.target.value as ChartType)}
                    >
                      <option value="column">Column</option>
                      <option value="bar">Bar</option>
                      <option value="line">Line</option>
                      <option value="pie">Pie</option>
                    </Select>
                  </div>
                  <div>
                    <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                      {t("presentations.chartCategoriesField")}
                    </label>
                    <Input
                      value={editChartCategories}
                      onChange={(e) => setEditChartCategories(e.target.value)}
                      className="h-8 text-xs"
                    />
                  </div>
                </div>
                <div>
                  <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                    {t("presentations.chartSeriesField")}
                  </label>
                  <Textarea
                    rows={3}
                    value={editChartSeriesJson}
                    onChange={(e) => setEditChartSeriesJson(e.target.value)}
                    className="text-xs font-mono"
                  />
                </div>
              </div>
            ) : editLayout === "references" ? (
              <div>
                <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                  {t("presentations.referencesField")}
                </label>
                <Textarea
                  rows={4}
                  value={editReferencesText}
                  onChange={(e) => setEditReferencesText(e.target.value)}
                  className="text-xs"
                />
              </div>
            ) : (
              <div>
                <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                  {t("presentations.bulletsField")}
                </label>
                <Textarea
                  rows={4}
                  value={editBulletsText}
                  onChange={(e) => setEditBulletsText(e.target.value)}
                  className="text-xs"
                />
              </div>
            )}

            <div className="flex flex-wrap items-center gap-2 pt-1">
              <Input
                value={regenInstruction}
                onChange={(e) => setRegenInstruction(e.target.value)}
                placeholder={t("presentations.regenPlaceholder")}
                className="flex-1 h-8 text-xs"
              />
              <Button
                variant="outline"
                size="sm"
                disabled={regenerating || !regenInstruction.trim()}
                onClick={() => void handleRegenerateSlide()}
              >
                {regenerating ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <RefreshCw className="h-3.5 w-3.5" />
                )}
                {regenerating
                  ? t("presentations.regenerating")
                  : t("presentations.regenerateSlide")}
              </Button>
              <Button
                size="sm"
                disabled={savingSlide}
                onClick={() => void handleSaveSlide()}
              >
                <Save className="h-3.5 w-3.5" />
                {savingSlide ? t("presentations.saving") : t("presentations.saveSlide")}
              </Button>
            </div>
          </Card>
        ) : null}
      </section>

      {/* RIGHT PANEL: Theme Switcher, Speaker Notes, Guardrails & PPTX Export */}
      <aside className="lg:col-span-4 border-l aero-glass-panel flex flex-col min-h-0 p-4 space-y-4 overflow-y-auto">
        <div className="flex items-center justify-between gap-2">
          <Select
            className="flex-1 h-8 text-xs"
            value={activeDeck.theme}
            onChange={(e) => void handleThemeSwitch(e.target.value as PresentationTheme)}
          >
            {(Object.keys(THEME_PREVIEWS) as PresentationTheme[]).map((themeId) => (
              <option key={themeId} value={themeId}>
                {t(`presentations.themes.${themeId}`)}
              </option>
            ))}
          </Select>

          <Button size="sm" disabled={exporting} onClick={() => void handleExportPptx()}>
            {exporting ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Download className="h-3.5 w-3.5" />
            )}
            {exporting ? t("presentations.exporting") : t("presentations.exportPptx")}
          </Button>
        </div>

        {/* Speaker Notes */}
        {activeSlide ? (
          <Card className="p-3 space-y-2">
            <label className="block text-xs font-semibold text-[var(--text-primary)]">
              {t("presentations.speakerNotesTitle")}
            </label>
            <Textarea
              rows={5}
              value={editNotes}
              onChange={(e) => setEditNotes(e.target.value)}
              placeholder={t("presentations.speakerNotesPlaceholder")}
              className="text-xs"
            />
          </Card>
        ) : null}

        {/* Guardrail Warnings */}
        {activeSlide ? (
          <Card className="p-3 space-y-2">
            <h4 className="text-xs font-semibold text-[var(--text-primary)]">
              {t("presentations.warningsTitle")}
            </h4>
            {activeSlide.warnings.length === 0 ? (
              <p className="text-[11px] text-[var(--status-success)]">
                {t("presentations.noWarnings")}
              </p>
            ) : (
              <ul className="space-y-1.5">
                {activeSlide.warnings.map((w, i) => (
                  <li
                    key={i}
                    className="text-[11px] text-amber-900 bg-[var(--status-warning-bg)] border border-amber-200 rounded px-2.5 py-1.5"
                  >
                    {w}
                  </li>
                ))}
              </ul>
            )}
          </Card>
        ) : null}

        {/* Mapped Sources */}
        {activeSlide && activeSlide.mapped_source_ids.length > 0 ? (
          <Card className="p-3 space-y-1.5">
            <h4 className="text-xs font-semibold text-[var(--text-primary)]">
              {t("presentations.mappedSourcesTitle")}
            </h4>
            {activeSlide.mapped_source_ids.map((sid) => {
              const src = sourceById.get(sid);
              return (
                <div
                  key={sid}
                  className="text-[11px] text-[var(--text-secondary)] bg-[var(--surface-panel)] border border-[var(--border-subtle)] rounded px-2 py-1"
                >
                  {src ? `${src.title} (${src.publication_year || t("research.nd")})` : sid}
                </div>
              );
            })}
          </Card>
        ) : null}
      </aside>
    </div>
  );
}
