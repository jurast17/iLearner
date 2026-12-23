"use client";

import React, { useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  Download,
  FileText,
  FolderOpen,
  MessageSquare,
  Pencil,
  Plus,
  Settings,
  Trash2,
  Upload,
} from "lucide-react";
import { useWorkspaceShell } from "@/components/layout/AppShell";
import { ProjectDialog } from "@/components/projects/ProjectDialog";
import { Badge, Button, Card } from "@/components/ui/primitives";
import { useToast } from "@/components/ui/ToastProvider";
import { api, ApiError } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { formatRelativeDate } from "@/lib/utils";
import type { Project } from "@/types/api";

export default function ProjectsHomePage() {
  const router = useRouter();
  const { locale, t } = useI18n();
  const { pushToast } = useToast();
  const { projects, loadingProjects, refreshProjects } = useWorkspaceShell();
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editingProject, setEditingProject] = useState<Project | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [importingBundle, setImportingBundle] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const importInputRef = useRef<HTMLInputElement | null>(null);

  const handleExportBundle = async (project: Project) => {
    setError(null);
    try {
      const { blob, filename } = await api.exportProjectBundle(project.id);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      pushToast(t("projectsHome.bundleExported", { filename }), "success");
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : t("projectsHome.bundleFailed");
      setError(msg);
      pushToast(msg, "error");
    }
  };

  const handleImportBundleFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setImportingBundle(true);
    setError(null);
    try {
      const imported = await api.importProjectBundle(file);
      await refreshProjects();
      pushToast(t("projectsHome.bundleImported", { title: imported.title }), "success");
      router.push(`/project?id=${imported.id}`);
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : t("projectsHome.bundleFailed");
      setError(msg);
      pushToast(msg, "error");
    } finally {
      setImportingBundle(false);
    }
  };

  const handleDelete = async (project: Project) => {
    if (!window.confirm(t("projectsHome.deleteConfirm", { title: project.title }))) {
      return;
    }
    setDeletingId(project.id);
    setError(null);
    try {
      await api.deleteProject(project.id);
      await refreshProjects();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t("projectsHome.deleteFailed"));
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <div className="p-6 max-w-6xl w-full mx-auto space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[var(--text-primary)]">
            {t("projectsHome.title")}
          </h1>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            {t("projectsHome.subtitle")}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <input
            ref={importInputRef}
            type="file"
            accept=".zip"
            className="hidden"
            onChange={(e) => void handleImportBundleFile(e)}
          />
          <Button
            variant="outline"
            disabled={importingBundle}
            onClick={() => importInputRef.current?.click()}
          >
            <Upload className="h-4 w-4" />
            {importingBundle ? t("projectsHome.importingBundle") : t("projectsHome.importBundle")}
          </Button>
          <Link href="/settings">
            <Button variant="outline">
              <Settings className="h-4 w-4" />
              {t("projectsHome.aiSettings")}
            </Button>
          </Link>
          <Button
            onClick={() => {
              setEditingProject(null);
              setDialogOpen(true);
            }}
          >
            <Plus className="h-4 w-4" />
            {t("projectsHome.newProject")}
          </Button>
        </div>
      </div>

      {error ? (
        <div className="rounded-[var(--radius-control)] border border-red-200 bg-[var(--status-danger-bg)] px-4 py-2.5 text-sm text-[var(--status-danger)]">
          {error}
        </div>
      ) : null}

      {/* Project Grid */}
      {loadingProjects ? (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {[1, 2, 3].map((item) => (
            <Card key={item} className="p-5 h-44 animate-pulse bg-[var(--surface-panel)]" />
          ))}
        </div>
      ) : projects.length === 0 ? (
        <Card className="p-10 text-center bg-[var(--surface-panel)]">
          <FolderOpen className="h-10 w-10 text-[var(--accent-primary)] mx-auto mb-3" />
          <h2 className="text-base font-semibold text-[var(--text-primary)]">
            {t("projectsHome.emptyTitle")}
          </h2>
          <p className="mt-1 text-sm text-[var(--text-secondary)] max-w-md mx-auto">
            {t("projectsHome.emptyBody")}
          </p>
          <div className="mt-5 flex justify-center gap-2">
            <Button
              onClick={() => {
                setEditingProject(null);
                setDialogOpen(true);
              }}
            >
              <Plus className="h-4 w-4" />
              {t("projectsHome.createProject")}
            </Button>
            <Link href="/settings">
              <Button variant="outline">{t("projectsHome.configureAiKey")}</Button>
            </Link>
          </div>
        </Card>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {projects.map((proj) => (
            <Card key={proj.id} className="p-5 flex flex-col justify-between hover:border-[var(--border-strong)] transition-colors">
              <div>
                <div className="flex items-start justify-between gap-2">
                  <Link
                    href={`/project?id=${proj.id}`}
                    className="text-base font-semibold text-[var(--text-primary)] hover:text-[var(--accent-primary)] line-clamp-2"
                  >
                    {proj.title}
                  </Link>
                  <div className="flex items-center gap-1 shrink-0">
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={t("projectsHome.exportBundleAria", { title: proj.title })}
                      title={t("projectsHome.exportBundleAria", { title: proj.title })}
                      onClick={() => void handleExportBundle(proj)}
                    >
                      <Download className="h-3.5 w-3.5" />
                    </Button>
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={t("projectsHome.editAria", { title: proj.title })}
                      onClick={() => {
                        setEditingProject(proj);
                        setDialogOpen(true);
                      }}
                    >
                      <Pencil className="h-3.5 w-3.5" />
                    </Button>
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={t("projectsHome.deleteAria", { title: proj.title })}
                      disabled={deletingId === proj.id}
                      onClick={() => handleDelete(proj)}
                      className="text-[var(--status-danger)] hover:bg-[var(--status-danger-bg)] hover:text-[var(--status-danger)]"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </Button>
                  </div>
                </div>

                <div className="mt-2 flex flex-wrap items-center gap-1.5">
                  <Badge variant="accent">
                    {t(`common.modes.${proj.academic_mode}`)}
                  </Badge>
                  <Badge variant="neutral" className="uppercase">
                    {proj.language}
                  </Badge>
                </div>

                <p className="mt-2.5 text-xs text-[var(--text-secondary)] line-clamp-2 min-h-8">
                  {proj.description || t("projectsHome.noDescription")}
                </p>
              </div>

              <div className="mt-4 pt-3 border-t border-[var(--border-subtle)] flex items-center justify-between">
                <div className="flex items-center gap-3 text-xs text-[var(--text-muted)]">
                  <span className="inline-flex items-center gap-1">
                    <FileText className="h-3.5 w-3.5" />
                    {proj.document_count}
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <MessageSquare className="h-3.5 w-3.5" />
                    {proj.message_count}
                  </span>
                  <span>{formatRelativeDate(proj.updated_at, locale)}</span>
                </div>

                <Link href={`/project?id=${proj.id}`}>
                  <Button variant="secondary" size="sm">
                    {t("common.open")}
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Button>
                </Link>
              </div>
            </Card>
          ))}
        </div>
      )}

      <ProjectDialog
        open={dialogOpen}
        onClose={() => setDialogOpen(false)}
        project={editingProject}
        onSaved={async (saved) => {
          await refreshProjects();
          if (!editingProject) {
            router.push(`/project?id=${saved.id}`);
          }
        }}
      />
    </div>
  );
}
