"use client";

import React, { useRef, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  CheckCircle2,
  GraduationCap,
  Loader2,
  Save,
  Sparkles,
  UploadCloud,
} from "lucide-react";
import { Badge, Button, Card, Input, Select, Textarea } from "@/components/ui/primitives";
import { api, ApiError } from "@/lib/api";
import { useI18n, type Translator } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import type {
  AcademicMode,
  CitationStyle,
  ConfidenceEntry,
  ConfidenceStatus,
  ParsedRequirementsDraft,
  ProjectDocument,
  UniversityProfileRead,
  UniversityRules,
} from "@/types/api";

interface RequirementsTabProps {
  projectId: string;
  documents: ProjectDocument[];
  profiles: UniversityProfileRead[];
  activeProfileId: string | null;
  hasAiProvider: boolean;
  onDocumentsChanged: () => Promise<void>;
  onProfilesChanged: () => Promise<void>;
}

const DEFAULT_RULES: UniversityRules = {
  document_structure: ["Вступ", "Розділ 1", "Розділ 2", "Висновки", "Список використаних джерел"],
  formatting: {
    font_family: "Times New Roman",
    font_size_pt: 14,
    line_spacing: 1.5,
    margins_mm: { top: 20, bottom: 20, left: 30, right: 15 },
    alignment: "justify",
  },
  citation_style: "dstu-8302-2015",
  length_limits: { min_pages: null, max_pages: null, min_words: null, max_words: null },
  source_requirements: {
    min_total_sources: null,
    min_foreign_sources: null,
    max_age_years: null,
    required_source_types: [],
  },
  language_restrictions: { allowed_languages: ["uk", "en"], excluded_languages: ["ru"] },
  domain_restrictions: { excluded_domains: [".ru", ".su", ".рф", "cyberleninka.ru"] },
  submission_notes: null,
};

function ConfidenceBadge({
  entry,
  t,
}: {
  entry?: ConfidenceEntry;
  t: Translator;
}) {
  if (!entry) return null;
  const variant: Record<ConfidenceStatus, "success" | "warning" | "danger"> = {
    explicit: "success",
    inferred: "warning",
    uncertain: "danger",
  };
  const label: Record<ConfidenceStatus, string> = {
    explicit: t("requirements.confidence.explicit"),
    inferred: t("requirements.confidence.inferred"),
    uncertain: t("requirements.confidence.uncertain"),
  };
  return (
    <Badge
      variant={variant[entry.status]}
      title={entry.quote || entry.note || undefined}
    >
      {label[entry.status]}
    </Badge>
  );
}

export function RequirementsTab({
  projectId,
  documents,
  profiles,
  activeProfileId,
  hasAiProvider,
  onDocumentsChanged,
  onProfilesChanged,
}: RequirementsTabProps) {
  const { t } = useI18n();
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const activeProfile = profiles.find((p) => p.id === activeProfileId) || null;

  const [selectedDocId, setSelectedDocId] = useState<string>(documents[0]?.id || "");
  const [dragging, setDragging] = useState(false);
  const [detectPhase, setDetectPhase] = useState<"idle" | "uploading" | "extracting">("idle");
  const [saving, setSaving] = useState(false);

  const [profileName, setProfileName] = useState(activeProfile?.name || "");
  const [institution, setInstitution] = useState(activeProfile?.institution || "");
  const [academicMode, setAcademicMode] = useState<AcademicMode>(
    activeProfile?.academic_mode || "coursework"
  );
  const [isReusable, setIsReusable] = useState(true);
  const [sourceDocId, setSourceDocId] = useState<string | null>(
    activeProfile?.source_document_id || null
  );
  const [rules, setRules] = useState<UniversityRules>(activeProfile?.rules || DEFAULT_RULES);
  const [confidenceMap, setConfidenceMap] = useState<Record<string, ConfidenceEntry>>(
    activeProfile?.confidence_map || {}
  );
  const [modelUsed, setModelUsed] = useState<string | null>(null);
  const [truncationWarning, setTruncationWarning] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const isBusy = detectPhase !== "idle";

  const applyExtractedDraft = (draft: ParsedRequirementsDraft) => {
    setProfileName(draft.suggested_name);
    setInstitution(draft.suggested_institution || "");
    setAcademicMode(draft.suggested_academic_mode);
    setSourceDocId(draft.source_document_id);
    setRules(draft.rules);
    setConfidenceMap(draft.confidence_map || {});
    setModelUsed(draft.model_used);
    setTruncationWarning(draft.was_truncated ? draft.truncation_warning || null : null);
  };

  const loadFromProfile = (profile: UniversityProfileRead | null) => {
    if (!profile) {
      setProfileName("");
      setInstitution("");
      setRules(DEFAULT_RULES);
      setConfidenceMap({});
      setSourceDocId(null);
      return;
    }
    setProfileName(profile.name);
    setInstitution(profile.institution || "");
    setAcademicMode(profile.academic_mode);
    setSourceDocId(profile.source_document_id);
    setRules(profile.rules);
    setConfidenceMap(profile.confidence_map || {});
    setIsReusable(profile.is_reusable_template);
  };

  const handleAttachExisting = async (profileId: string) => {
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      await api.attachProjectProfile(projectId, profileId || null);
      const found = profiles.find((p) => p.id === profileId) || null;
      loadFromProfile(found);
      await onProfilesChanged();
      setStatusMessage(
        found
          ? t("requirements.messages.attachedProfile", { name: found.name })
          : t("requirements.messages.detachedProfile")
      );
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.message : t("requirements.messages.attachFailed")
      );
    }
  };

  // Path 1: Direct drag-and-drop / file picker -> upload to project -> auto-detect requirements in 1 seamless flow
  const handleUploadAndAutoDetect = async (files: FileList | null) => {
    if (!files || files.length === 0 || isBusy) return;
    setErrorMessage(null);
    setStatusMessage(null);
    setTruncationWarning(null);
    setDetectPhase("uploading");
    try {
      const uploaded = await api.uploadDocument(projectId, files[0]);
      await onDocumentsChanged();
      setSelectedDocId(uploaded.id);

      setDetectPhase("extracting");
      const draft = await api.parseRequirements(projectId, uploaded.id);
      applyExtractedDraft(draft);
      setStatusMessage(
        t("requirements.messages.uploadAndExtracted", {
          filename: uploaded.original_filename,
          model: draft.model_used,
        })
      );
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.message : t("requirements.messages.extractFailed")
      );
    } finally {
      setDetectPhase("idle");
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  // Path 2: Auto-detect from an already uploaded project document
  const handleExtractExisting = async (docIdOverride?: string) => {
    const docId = docIdOverride || selectedDocId || documents[0]?.id;
    if (!docId) {
      setErrorMessage(t("requirements.messages.selectDocFirst"));
      return;
    }
    setDetectPhase("extracting");
    setErrorMessage(null);
    setStatusMessage(null);
    setTruncationWarning(null);
    try {
      const draft = await api.parseRequirements(projectId, docId);
      applyExtractedDraft(draft);
      setStatusMessage(
        t("requirements.messages.extractedSuccess", { model: draft.model_used })
      );
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.message : t("requirements.messages.extractFailed")
      );
    } finally {
      setDetectPhase("idle");
    }
  };

  const handleSaveProfile = async (updateAttachedOnly = false) => {
    const trimmedName = profileName.trim();
    if (!trimmedName) {
      setErrorMessage(t("requirements.messages.enterProfileName"));
      return;
    }
    setSaving(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      if (updateAttachedOnly && activeProfile) {
        const updated = await api.updateProfile(activeProfile.id, {
          name: trimmedName,
          institution: institution.trim() || null,
          academic_mode: academicMode,
          rules,
          confidence_map: confidenceMap,
          is_reusable_template: isReusable,
        });
        await onProfilesChanged();
        setStatusMessage(t("requirements.messages.updatedProfile", { name: updated.name }));
      } else {
        const saved = await api.createProfile({
          name: trimmedName,
          institution: institution.trim() || null,
          academic_mode: academicMode,
          source_document_id: sourceDocId,
          rules,
          confidence_map: confidenceMap,
          is_reusable_template: isReusable,
          attach_to_project_id: projectId,
        });
        await onProfilesChanged();
        setStatusMessage(t("requirements.messages.savedProfile", { name: saved.name }));
      }
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.message : t("requirements.messages.saveFailed")
      );
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="p-6 max-w-6xl w-full mx-auto space-y-5 overflow-y-auto h-full">
      {/* Top Bar: Auto-Detect Hero + Profile Switcher */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <Card className="lg:col-span-8 p-4 space-y-3 bg-[var(--surface-panel)] border-[var(--border-strong)]">
          <div className="flex items-start justify-between gap-2 flex-wrap">
            <div>
              <div className="flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-[var(--accent-primary)]" />
                <h2 className="text-sm font-semibold text-[var(--text-primary)]">
                  {t("requirements.autoDetectTitle")}
                </h2>
              </div>
              <p className="text-[11px] text-[var(--text-secondary)] mt-0.5">
                {t("requirements.autoDetectSubtitle")}
              </p>
            </div>
            {modelUsed ? (
              <Badge variant="accent" className="font-mono text-[10px]">
                {t("requirements.parsedBy", { model: modelUsed })}
              </Badge>
            ) : null}
          </div>

          {/* Path 1: Seamless Dropzone / File Picker */}
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragging(false);
              void handleUploadAndAutoDetect(e.dataTransfer.files);
            }}
            onClick={() => !isBusy && fileInputRef.current?.click()}
            role="button"
            tabIndex={0}
            onKeyDown={(e) => {
              if ((e.key === "Enter" || e.key === " ") && !isBusy) {
                e.preventDefault();
                fileInputRef.current?.click();
              }
            }}
            className={cn(
              "border-2 border-dashed rounded-[var(--radius-panel)] p-3.5 text-center cursor-pointer transition-colors bg-[var(--surface-window)]",
              dragging
                ? "border-[var(--accent-primary)] bg-[var(--accent-glow)]"
                : "border-[var(--border-strong)] hover:border-[var(--accent-primary)]",
              isBusy ? "opacity-75 pointer-events-none" : ""
            )}
          >
            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.docx,.txt"
              className="hidden"
              onChange={(e) => void handleUploadAndAutoDetect(e.target.files)}
            />
            <div className="flex flex-col items-center gap-1">
              {isBusy ? (
                <Loader2 className="h-5 w-5 text-[var(--accent-primary)] animate-spin" />
              ) : (
                <UploadCloud className="h-5 w-5 text-[var(--accent-primary)]" />
              )}
              <p className="text-xs font-medium text-[var(--text-primary)]">
                {detectPhase === "uploading"
                  ? t("requirements.uploadingPhase")
                  : detectPhase === "extracting"
                  ? t("requirements.extractingPhase")
                  : t("requirements.dropTitle")}
              </p>
              <p className="text-[11px] text-[var(--text-muted)]">
                {t("requirements.dropSub")}
              </p>
            </div>
          </div>

          {/* Path 2: Quick Dropdown for Existing Uploaded Document */}
          <div className="flex flex-wrap items-center gap-2 pt-0.5">
            <span className="text-[11px] text-[var(--text-muted)]">
              {t("requirements.existingDocLabel")}
            </span>
            <Select
              className="flex-1 min-w-48 h-8 text-xs"
              value={selectedDocId || documents[0]?.id || ""}
              onChange={(e) => setSelectedDocId(e.target.value)}
              aria-label={t("requirements.guidelineSelectAria")}
              disabled={isBusy}
            >
              {documents.length === 0 ? (
                <option value="">{t("requirements.noDocumentsOption")}</option>
              ) : (
                documents.map((doc) => (
                  <option key={doc.id} value={doc.id}>
                    {doc.original_filename} ({doc.file_type.toUpperCase()})
                  </option>
                ))
              )}
            </Select>

            <Button
              size="sm"
              disabled={isBusy || documents.length === 0}
              onClick={() => void handleExtractExisting()}
            >
              {detectPhase === "extracting" ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Sparkles className="h-3.5 w-3.5" />
              )}
              {isBusy
                ? t("requirements.autoDetectingButton")
                : t("requirements.autoDetectButton")}
            </Button>
          </div>
        </Card>

        <Card className="lg:col-span-4 p-4 space-y-3 bg-[var(--surface-panel)] flex flex-col justify-between">
          <div className="space-y-2.5">
            <div className="flex items-center gap-2">
              <GraduationCap className="h-4 w-4 text-[var(--accent-primary)]" />
              <h2 className="text-sm font-semibold text-[var(--text-primary)]">
                {t("requirements.activeProfileTitle")}
              </h2>
            </div>
            <Select
              className="w-full text-xs"
              value={activeProfileId || ""}
              onChange={(e) => void handleAttachExisting(e.target.value)}
              aria-label={t("requirements.selectProfileAria")}
            >
              <option value="">{t("requirements.noProfileOption")}</option>
              {profiles.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} {p.institution ? `(${p.institution})` : ""}
                </option>
              ))}
            </Select>
          </div>
          <p className="text-[11px] text-[var(--text-muted)]">
            {t("requirements.activeProfileHint")}
          </p>
        </Card>
      </div>

      {/* Warning when no AI provider is connected */}
      {!hasAiProvider ? (
        <div className="rounded-[var(--radius-control)] border border-amber-200 bg-[var(--status-warning-bg)] px-4 py-2.5 text-xs text-amber-900 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-start gap-2">
            <AlertTriangle className="h-4 w-4 text-[var(--status-warning)] shrink-0 mt-0.5" />
            <div>
              <span className="font-semibold">{t("requirements.noAiTitle")}</span>{" "}
              <span>{t("requirements.noAiBody")}</span>
            </div>
          </div>
          <Link href="/settings">
            <Button size="sm" variant="outline">
              {t("requirements.configureAiButton")}
            </Button>
          </Link>
        </div>
      ) : null}

      {statusMessage ? (
        <div className="rounded-[var(--radius-control)] border border-green-200 bg-[var(--status-success-bg)] px-4 py-2.5 text-xs text-[var(--status-success)] flex items-center gap-2">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{statusMessage}</span>
        </div>
      ) : null}

      {truncationWarning ? (
        <div className="rounded-[var(--radius-control)] border border-amber-200 bg-[var(--status-warning-bg)] px-4 py-2.5 text-xs text-amber-900 flex items-start gap-2">
          <AlertTriangle className="h-4 w-4 text-[var(--status-warning)] shrink-0 mt-0.5" />
          <span>{truncationWarning}</span>
        </div>
      ) : null}

      {errorMessage ? (
        <div className="rounded-[var(--radius-control)] border border-red-200 bg-[var(--status-danger-bg)] px-4 py-2.5 text-xs text-[var(--status-danger)]">
          {errorMessage}
        </div>
      ) : null}

      {/* Category-Grouped Rules Editor */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Structure */}
        <Card className="p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-[var(--text-primary)]">
              {t("requirements.sections.structureTitle")}
            </h3>
            <ConfidenceBadge entry={confidenceMap["document_structure"]} t={t} />
          </div>
          {confidenceMap["document_structure"]?.quote ? (
            <p className="text-[11px] italic text-[var(--text-muted)] bg-[var(--surface-panel)] px-2.5 py-1.5 rounded border border-[var(--border-subtle)]">
              &ldquo;{confidenceMap["document_structure"].quote}&rdquo;
            </p>
          ) : null}
          <div>
            <label className="block text-xs text-[var(--text-secondary)] mb-1">
              {t("requirements.sections.requiredSectionsLabel")}
            </label>
            <Textarea
              rows={5}
              value={rules.document_structure.join("\n")}
              onChange={(e) =>
                setRules((prev) => ({
                  ...prev,
                  document_structure: e.target.value
                    .split("\n")
                    .map((s) => s.trim())
                    .filter(Boolean),
                }))
              }
            />
          </div>
        </Card>

        {/* Formatting */}
        <Card className="p-4 space-y-3">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <h3 className="text-sm font-semibold text-[var(--text-primary)]">
              {t("requirements.sections.formattingTitle")}
            </h3>
            <div className="flex items-center gap-1.5">
              <ConfidenceBadge entry={confidenceMap["formatting.font_family"]} t={t} />
              <ConfidenceBadge entry={confidenceMap["formatting.margins_mm"]} t={t} />
            </div>
          </div>
          {confidenceMap["formatting.margins_mm"]?.note ? (
            <p className="text-[11px] text-[var(--text-muted)] bg-[var(--surface-panel)] px-2.5 py-1.5 rounded border border-[var(--border-subtle)]">
              {confidenceMap["formatting.margins_mm"].note}
            </p>
          ) : null}
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
            <div>
              <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                {t("requirements.sections.font")}
              </label>
              <Input
                value={rules.formatting.font_family || ""}
                onChange={(e) =>
                  setRules((prev) => ({
                    ...prev,
                    formatting: { ...prev.formatting, font_family: e.target.value || null },
                  }))
                }
              />
            </div>
            <div>
              <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                {t("requirements.sections.sizePt")}
              </label>
              <Input
                type="number"
                value={rules.formatting.font_size_pt ?? ""}
                onChange={(e) =>
                  setRules((prev) => ({
                    ...prev,
                    formatting: {
                      ...prev.formatting,
                      font_size_pt: e.target.value ? Number(e.target.value) : null,
                    },
                  }))
                }
              />
            </div>
            <div>
              <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                {t("requirements.sections.lineSpacing")}
              </label>
              <Input
                type="number"
                step="0.1"
                value={rules.formatting.line_spacing ?? ""}
                onChange={(e) =>
                  setRules((prev) => ({
                    ...prev,
                    formatting: {
                      ...prev.formatting,
                      line_spacing: e.target.value ? Number(e.target.value) : null,
                    },
                  }))
                }
              />
            </div>
          </div>

          <div className="grid grid-cols-4 gap-2">
            {(
              [
                { side: "top", key: "marginTop" },
                { side: "bottom", key: "marginBottom" },
                { side: "left", key: "marginLeft" },
                { side: "right", key: "marginRight" },
              ] as const
            ).map(({ side, key }) => (
              <div key={side}>
                <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                  {t(`requirements.sections.${key}`)}
                </label>
                <Input
                  type="number"
                  value={rules.formatting.margins_mm[side] ?? ""}
                  onChange={(e) =>
                    setRules((prev) => ({
                      ...prev,
                      formatting: {
                        ...prev.formatting,
                        margins_mm: {
                          ...prev.formatting.margins_mm,
                          [side]: e.target.value ? Number(e.target.value) : null,
                        },
                      },
                    }))
                  }
                />
              </div>
            ))}
          </div>
        </Card>

        {/* Citation & Sources */}
        <Card className="p-4 space-y-3">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <h3 className="text-sm font-semibold text-[var(--text-primary)]">
              {t("requirements.sections.citationTitle")}
            </h3>
            <div className="flex items-center gap-1.5">
              <ConfidenceBadge entry={confidenceMap["citation_style"]} t={t} />
              <ConfidenceBadge entry={confidenceMap["length_limits"]} t={t} />
              <ConfidenceBadge
                entry={confidenceMap["source_requirements.min_total_sources"]}
                t={t}
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2.5">
            <div>
              <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                {t("requirements.sections.citationStyle")}
              </label>
              <Select
                className="w-full text-xs"
                value={rules.citation_style}
                onChange={(e) =>
                  setRules((prev) => ({
                    ...prev,
                    citation_style: e.target.value as CitationStyle,
                  }))
                }
              >
                <option value="dstu-8302-2015">{t("common.citationStyles.dstu")}</option>
                <option value="apa-7">{t("common.citationStyles.apa")}</option>
                <option value="mla">{t("common.citationStyles.mla")}</option>
                <option value="chicago">{t("common.citationStyles.chicago")}</option>
                <option value="harvard">{t("common.citationStyles.harvard")}</option>
                <option value="custom">{t("common.citationStyles.custom")}</option>
              </Select>
            </div>
            <div>
              <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                {t("requirements.sections.maxSourceAge")}
              </label>
              <Input
                type="number"
                value={rules.source_requirements.max_age_years ?? ""}
                placeholder={t("requirements.sections.maxSourceAgePlaceholder")}
                onChange={(e) =>
                  setRules((prev) => ({
                    ...prev,
                    source_requirements: {
                      ...prev.source_requirements,
                      max_age_years: e.target.value ? Number(e.target.value) : null,
                    },
                  }))
                }
              />
            </div>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
            <div>
              <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                {t("requirements.sections.minPages")}
              </label>
              <Input
                type="number"
                value={rules.length_limits.min_pages ?? ""}
                onChange={(e) =>
                  setRules((prev) => ({
                    ...prev,
                    length_limits: {
                      ...prev.length_limits,
                      min_pages: e.target.value ? Number(e.target.value) : null,
                    },
                  }))
                }
              />
            </div>
            <div>
              <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                {t("requirements.sections.maxPages")}
              </label>
              <Input
                type="number"
                value={rules.length_limits.max_pages ?? ""}
                onChange={(e) =>
                  setRules((prev) => ({
                    ...prev,
                    length_limits: {
                      ...prev.length_limits,
                      max_pages: e.target.value ? Number(e.target.value) : null,
                    },
                  }))
                }
              />
            </div>
            <div>
              <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                {t("requirements.sections.minWords")}
              </label>
              <Input
                type="number"
                value={rules.length_limits.min_words ?? ""}
                onChange={(e) =>
                  setRules((prev) => ({
                    ...prev,
                    length_limits: {
                      ...prev.length_limits,
                      min_words: e.target.value ? Number(e.target.value) : null,
                    },
                  }))
                }
              />
            </div>
            <div>
              <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                {t("requirements.sections.maxWords")}
              </label>
              <Input
                type="number"
                value={rules.length_limits.max_words ?? ""}
                onChange={(e) =>
                  setRules((prev) => ({
                    ...prev,
                    length_limits: {
                      ...prev.length_limits,
                      max_words: e.target.value ? Number(e.target.value) : null,
                    },
                  }))
                }
              />
            </div>
            <div>
              <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                {t("requirements.sections.minSources")}
              </label>
              <Input
                type="number"
                value={rules.source_requirements.min_total_sources ?? ""}
                onChange={(e) =>
                  setRules((prev) => ({
                    ...prev,
                    source_requirements: {
                      ...prev.source_requirements,
                      min_total_sources: e.target.value ? Number(e.target.value) : null,
                    },
                  }))
                }
              />
            </div>
            <div>
              <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                {t("requirements.sections.minForeign")}
              </label>
              <Input
                type="number"
                value={rules.source_requirements.min_foreign_sources ?? ""}
                onChange={(e) =>
                  setRules((prev) => ({
                    ...prev,
                    source_requirements: {
                      ...prev.source_requirements,
                      min_foreign_sources: e.target.value ? Number(e.target.value) : null,
                    },
                  }))
                }
              />
            </div>
          </div>
        </Card>

        {/* Language & Domain Restrictions */}
        <Card className="p-4 space-y-3">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <h3 className="text-sm font-semibold text-[var(--text-primary)]">
              {t("requirements.sections.restrictionsTitle")}
            </h3>
            <div className="flex items-center gap-1.5">
              <ConfidenceBadge entry={confidenceMap["language_restrictions"]} t={t} />
              <ConfidenceBadge entry={confidenceMap["domain_restrictions"]} t={t} />
            </div>
          </div>
          {confidenceMap["domain_restrictions"]?.note ? (
            <p className="text-[11px] text-[var(--text-muted)] bg-[var(--surface-panel)] px-2.5 py-1.5 rounded border border-[var(--border-subtle)]">
              {confidenceMap["domain_restrictions"].note}
            </p>
          ) : null}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            <div>
              <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                {t("requirements.sections.allowedLangs")}
              </label>
              <Input
                value={rules.language_restrictions.allowed_languages.join(", ")}
                onChange={(e) =>
                  setRules((prev) => ({
                    ...prev,
                    language_restrictions: {
                      ...prev.language_restrictions,
                      allowed_languages: e.target.value
                        .split(",")
                        .map((s) => s.trim().toLowerCase())
                        .filter(Boolean),
                    },
                  }))
                }
                placeholder="uk, en"
              />
            </div>
            <div>
              <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
                {t("requirements.sections.excludedLangs")}
              </label>
              <Input
                value={rules.language_restrictions.excluded_languages.join(", ")}
                onChange={(e) =>
                  setRules((prev) => ({
                    ...prev,
                    language_restrictions: {
                      ...prev.language_restrictions,
                      excluded_languages: e.target.value
                        .split(",")
                        .map((s) => s.trim().toLowerCase())
                        .filter(Boolean),
                    },
                  }))
                }
                placeholder="ru"
              />
            </div>
          </div>

          <div>
            <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
              {t("requirements.sections.excludedDomains")}
            </label>
            <Input
              value={rules.domain_restrictions.excluded_domains.join(", ")}
              onChange={(e) =>
                setRules((prev) => ({
                  ...prev,
                  domain_restrictions: {
                    excluded_domains: e.target.value
                      .split(",")
                      .map((s) => s.trim().toLowerCase())
                      .filter(Boolean),
                  },
                }))
              }
              placeholder=".ru, .su, .рф, cyberleninka.ru"
            />
          </div>

          <div>
            <label className="block text-[11px] text-[var(--text-secondary)] mb-1">
              {t("requirements.sections.submissionNotes")}
            </label>
            <Input
              value={rules.submission_notes || ""}
              onChange={(e) =>
                setRules((prev) => ({
                  ...prev,
                  submission_notes: e.target.value || null,
                }))
              }
              placeholder={t("requirements.sections.submissionNotesPlaceholder")}
            />
          </div>
        </Card>
      </div>

      {/* Save Profile Footer */}
      <Card className="p-4 bg-[var(--surface-panel)]">
        <div className="grid grid-cols-1 md:grid-cols-12 gap-3 items-end">
          <div className="md:col-span-4">
            <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
              {t("requirements.footer.profileName")}
            </label>
            <Input
              value={profileName}
              onChange={(e) => setProfileName(e.target.value)}
              placeholder={t("requirements.footer.profileNamePlaceholder")}
            />
          </div>
          <div className="md:col-span-2">
            <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
              {t("requirements.footer.institution")}
            </label>
            <Input
              value={institution}
              onChange={(e) => setInstitution(e.target.value)}
              placeholder={t("requirements.footer.institutionPlaceholder")}
            />
          </div>
          <div className="md:col-span-2">
            <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
              {t("requirements.footer.mode")}
            </label>
            <Select
              className="w-full text-xs"
              value={academicMode}
              onChange={(e) => setAcademicMode(e.target.value as AcademicMode)}
            >
              <option value="coursework">{t("common.modes.coursework")}</option>
              <option value="scientific_paper">{t("common.modes.scientific_paper")}</option>
              <option value="essay">{t("common.modes.essay")}</option>
              <option value="report">{t("common.modes.report")}</option>
              <option value="general">{t("common.modes.general")}</option>
            </Select>
          </div>
          <div className="md:col-span-4 flex flex-wrap items-center justify-end gap-2">
            <label className="inline-flex items-center gap-1.5 text-xs text-[var(--text-secondary)] cursor-pointer mr-auto">
              <input
                type="checkbox"
                checked={isReusable}
                onChange={(e) => setIsReusable(e.target.checked)}
                className="h-3.5 w-3.5 accent-[var(--accent-primary)]"
              />
              {t("requirements.footer.saveAsReusable")}
            </label>
            {activeProfile ? (
              <Button
                variant="outline"
                size="sm"
                onClick={() => void handleSaveProfile(true)}
                disabled={saving}
              >
                <Save className="h-3.5 w-3.5" />
                {t("requirements.footer.updateAttachedButton")}
              </Button>
            ) : null}
            <Button onClick={() => void handleSaveProfile(false)} disabled={saving} size="sm">
              {saving ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Save className="h-3.5 w-3.5" />
              )}
              {t("requirements.footer.saveButton")}
            </Button>
          </div>
        </div>
      </Card>
    </div>
  );
}
