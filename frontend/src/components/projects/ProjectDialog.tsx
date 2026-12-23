"use client";

import React, { useState } from "react";
import { Button, Dialog, Input, Select, Textarea } from "@/components/ui/primitives";
import { api, ApiError } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import type { AcademicMode, Project } from "@/types/api";

interface ProjectDialogProps {
  open: boolean;
  onClose: () => void;
  project?: Project | null;
  onSaved: (project: Project) => void;
}

function ProjectDialogForm({
  project,
  onClose,
  onSaved,
}: {
  project?: Project | null;
  onClose: () => void;
  onSaved: (project: Project) => void;
}) {
  const { t } = useI18n();
  const isEditing = Boolean(project);
  const [title, setTitle] = useState(project?.title || "");
  const [description, setDescription] = useState(project?.description || "");
  const [academicMode, setAcademicMode] = useState<AcademicMode>(
    project?.academic_mode || "coursework"
  );
  const [language, setLanguage] = useState(project?.language || "uk");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = title.trim();
    if (!trimmed) {
      setError(t("projectDialog.titleRequired"));
      return;
    }

    setSaving(true);
    setError(null);
    try {
      const saved =
        isEditing && project
          ? await api.updateProject(project.id, {
              title: trimmed,
              description: description.trim() || null,
              academic_mode: academicMode,
              language,
            })
          : await api.createProject({
              title: trimmed,
              description: description.trim() || null,
              academic_mode: academicMode,
              language,
            });
      onSaved(saved);
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t("projectDialog.saveFailed"));
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      <div>
        <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
          {t("projectDialog.titleLabel")}
        </label>
        <Input
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          placeholder={t("projectDialog.titlePlaceholder")}
          autoFocus
        />
      </div>

      <div>
        <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
          {t("projectDialog.descLabel")}
        </label>
        <Textarea
          rows={3}
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          placeholder={t("projectDialog.descPlaceholder")}
        />
      </div>

      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
            {t("projectDialog.modeLabel")}
          </label>
          <Select
            className="w-full"
            value={academicMode}
            onChange={(e) => setAcademicMode(e.target.value as AcademicMode)}
          >
            <option value="coursework">{t("common.modes.coursework")}</option>
            <option value="essay">{t("common.modes.essay")}</option>
            <option value="scientific_paper">{t("common.modes.scientific_paper")}</option>
            <option value="report">{t("common.modes.report")}</option>
            <option value="general">{t("common.modes.general")}</option>
          </Select>
        </div>

        <div>
          <label className="block text-xs font-medium text-[var(--text-secondary)] mb-1">
            {t("projectDialog.languageLabel")}
          </label>
          <Select
            className="w-full"
            value={language}
            onChange={(e) => setLanguage(e.target.value)}
          >
            <option value="uk">{t("projectDialog.langUk")}</option>
            <option value="en">{t("projectDialog.langEn")}</option>
            <option value="de">{t("projectDialog.langDe")}</option>
            <option value="pl">{t("projectDialog.langPl")}</option>
          </Select>
        </div>
      </div>

      {error ? (
        <p className="text-xs text-[var(--status-danger)] bg-[var(--status-danger-bg)] border border-red-200 rounded-[var(--radius-control)] px-3 py-2">
          {error}
        </p>
      ) : null}

      <div className="flex justify-end gap-2 pt-2">
        <Button variant="outline" onClick={onClose} disabled={saving}>
          {t("common.cancel")}
        </Button>
        <Button type="submit" disabled={saving}>
          {saving
            ? t("common.saving")
            : isEditing
            ? t("projectDialog.saveChanges")
            : t("projectDialog.createProject")}
        </Button>
      </div>
    </form>
  );
}

export function ProjectDialog({ open, onClose, project, onSaved }: ProjectDialogProps) {
  const { t } = useI18n();
  const isEditing = Boolean(project);
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={isEditing ? t("projectDialog.editTitle") : t("projectDialog.newTitle")}
      description={t("projectDialog.description")}
    >
      {open ? (
        <ProjectDialogForm
          key={project?.id || "new"}
          project={project}
          onClose={onClose}
          onSaved={onSaved}
        />
      ) : null}
    </Dialog>
  );
}
