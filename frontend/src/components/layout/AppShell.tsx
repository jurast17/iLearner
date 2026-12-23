"use client";

import React, { Suspense, createContext, useCallback, useContext, useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
} from "lucide-react";
import { ProjectDialog } from "@/components/projects/ProjectDialog";
import { UpdateManager } from "@/components/layout/UpdateManager";
import {
  AeroOrbLogo,
  AeroProjectsIcon,
  AeroSettingsIcon,
  AeroWorkspaceIcon,
} from "@/components/ui/AeroIcons";
import { Badge, Button, Select } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useTheme } from "@/lib/theme";
import { cn } from "@/lib/utils";
import type { AvatarColorOption, Project, UserProfileRead } from "@/types/api";

const AVATAR_GRADIENTS: Record<AvatarColorOption, string> = {
  aqua: "linear-gradient(180deg, #56b9ff 0%, #0b63c5 100%)",
  emerald: "linear-gradient(180deg, #73e88c 0%, #12842c 100%)",
  cyan: "linear-gradient(180deg, #67e3f7 0%, #067391 100%)",
  violet: "linear-gradient(180deg, #b392ff 0%, #582db3 100%)",
  amber: "linear-gradient(180deg, #ffd064 0%, #b86000 100%)",
  coral: "linear-gradient(180deg, #ff8a99 0%, #b51f33 100%)",
};

function computeInitials(profile: UserProfileRead | null): string {
  if (!profile) return "IL";
  if (profile.avatar_initials.trim()) return profile.avatar_initials.trim().slice(0, 3).toUpperCase();
  const words = profile.display_name.trim().split(/\s+/).filter(Boolean);
  if (words.length >= 2) return `${words[0][0]}${words[1][0]}`.toUpperCase();
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
  return "IL";
}

interface WorkspaceShellContextValue {
  projects: Project[];
  loadingProjects: boolean;
  backendHealthy: boolean | null;
  userProfile: UserProfileRead | null;
  refreshProjects: () => Promise<void>;
  refreshUserProfile: () => Promise<void>;
  openNewProjectDialog: () => void;
}

const WorkspaceShellContext = createContext<WorkspaceShellContextValue>({
  projects: [],
  loadingProjects: false,
  backendHealthy: null,
  userProfile: null,
  refreshProjects: async () => {},
  refreshUserProfile: async () => {},
  openNewProjectDialog: () => {},
});

export function useWorkspaceShell() {
  return useContext(WorkspaceShellContext);
}

function ActiveProjectIdBridge({ onChange }: { onChange: (id: string) => void }) {
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const id = pathname.startsWith("/project") ? searchParams.get("id") || "" : "";
  useEffect(() => {
    onChange(id);
  }, [id, onChange]);
  return null;
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { locale, setLocale, t } = useI18n();
  const { theme, setTheme } = useTheme();
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [projects, setProjects] = useState<Project[]>([]);
  const [userProfile, setUserProfile] = useState<UserProfileRead | null>(null);
  const [loadingProjects, setLoadingProjects] = useState(true);
  const [backendHealthy, setBackendHealthy] = useState<boolean | null>(null);
  const [createDialogOpen, setCreateDialogOpen] = useState(false);
  const [activeProjectId, setActiveProjectId] = useState("");

  const refreshProjects = useCallback(async () => {
    try {
      const list = await api.listProjects();
      setProjects(list);
    } catch {
      // handled via health badge
    } finally {
      setLoadingProjects(false);
    }
  }, []);

  const refreshUserProfile = useCallback(async () => {
    try {
      const profile = await api.getUserProfile();
      setUserProfile(profile);
    } catch {
      // ignore if backend offline
    }
  }, []);

  useEffect(() => {
    let mounted = true;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let attempts = 0;

    async function initShell() {
      try {
        await api.health();
        if (!mounted) return;
        setBackendHealthy(true);
        const [list, profile] = await Promise.all([
          api.listProjects(),
          api.getUserProfile().catch(() => null),
        ]);
        if (mounted) {
          setProjects(list);
          if (profile) setUserProfile(profile);
          setLoadingProjects(false);
        }
      } catch {
        if (!mounted) return;
        setBackendHealthy(false);
        // Retry automatically while bundled desktop sidecar starts up
        attempts += 1;
        if (attempts <= 16) {
          timer = setTimeout(() => void initShell(), 1200);
        } else {
          setLoadingProjects(false);
        }
      }
    }
    void initShell();
    return () => {
      mounted = false;
      if (timer) clearTimeout(timer);
    };
  }, []);

  const handleSelectProject = (projectId: string) => {
    if (!projectId) {
      router.push("/");
      return;
    }
    router.push(`/project?id=${projectId}`);
  };

  const handleProjectCreated = (project: Project) => {
    refreshProjects();
    router.push(`/project?id=${project.id}`);
  };

  return (
    <WorkspaceShellContext.Provider
      value={{
        projects,
        loadingProjects,
        backendHealthy,
        userProfile,
        refreshProjects,
        refreshUserProfile,
        openNewProjectDialog: () => setCreateDialogOpen(true),
      }}
    >
      <div className="min-h-screen flex flex-col aero-backdrop text-[var(--text-primary)]">
        <Suspense fallback={null}>
          <ActiveProjectIdBridge onChange={setActiveProjectId} />
        </Suspense>
        {/* Top Frosted Aero Window Bar */}
        <header className="h-13 shrink-0 border-b aero-chrome px-3 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 min-w-0">
            <Button
              variant="ghost"
              size="icon"
              onClick={() => setSidebarOpen((prev) => !prev)}
              aria-label={sidebarOpen ? t("shell.collapseSidebar") : t("shell.expandSidebar")}
              title={sidebarOpen ? t("shell.collapseSidebar") : t("shell.expandSidebar")}
            >
              {sidebarOpen ? (
                <PanelLeftClose className="h-4 w-4" />
              ) : (
                <PanelLeftOpen className="h-4 w-4" />
              )}
            </Button>
            <Link href="/" className="flex items-center gap-2 font-semibold tracking-tight text-sm">
              <AeroOrbLogo className="h-7 w-7 shrink-0" />
              <span>iLearner</span>
            </Link>
            <Badge variant="accent" className="hidden sm:inline-flex">
              {t("shell.milestoneBadge")}
            </Badge>
          </div>

          <div className="flex items-center gap-2">
            <div className="flex items-center gap-2">
              <span className="hidden md:inline text-xs text-[var(--text-secondary)]">
                {t("shell.projectLabel")}
              </span>
              <Select
                aria-label={t("shell.projectSelectorAria")}
                value={activeProjectId}
                onChange={(e) => handleSelectProject(e.target.value)}
                className="w-40 sm:w-56 h-8 text-xs"
              >
                <option value="">{t("shell.allProjectsHome")}</option>
                {projects.map((proj) => (
                  <option key={proj.id} value={proj.id}>
                    {proj.title}
                  </option>
                ))}
              </Select>
            </div>

            {/* Desktop Auto-Updater (Tauri only) */}
            <UpdateManager />

            {/* Visual Theme Switcher (Frutiger Aero / Clean Light) */}
            <div
              role="group"
              aria-label={t("shell.themeToggleAria")}
              className="hidden sm:inline-flex aqua-segmented rounded-[var(--radius-control)] p-0.5 shrink-0"
            >
              {(
                [
                  { id: "frutiger-aero", label: t("shell.themeAero") },
                  { id: "clean", label: t("shell.themeClean") },
                ] as const
              ).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setTheme(opt.id)}
                  aria-pressed={theme === opt.id}
                  className={cn(
                    "px-2 py-1 text-[11px] font-semibold rounded-[var(--radius-control)] transition-colors cursor-pointer",
                    theme === opt.id
                      ? "aqua-segmented-active"
                      : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  )}
                >
                  {opt.label}
                </button>
              ))}
            </div>

            {/* UI Language Switcher (strictly UI chrome, separate from project content language) */}
            <div
              role="group"
              aria-label={t("shell.languageToggleAria")}
              className="inline-flex aqua-segmented rounded-[var(--radius-control)] p-0.5 shrink-0"
            >
              {(
                [
                  { id: "uk", label: "UA" },
                  { id: "en", label: "EN" },
                ] as const
              ).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setLocale(opt.id)}
                  aria-pressed={locale === opt.id}
                  className={cn(
                    "px-2 py-1 text-[11px] font-semibold rounded-[var(--radius-control)] transition-colors cursor-pointer",
                    locale === opt.id
                      ? "aqua-segmented-active"
                      : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  )}
                >
                  {opt.label}
                </button>
              ))}
            </div>

            <Badge
              variant={
                backendHealthy === true
                  ? "success"
                  : backendHealthy === false
                  ? "danger"
                  : "neutral"
              }
              title={t("shell.apiTooltip")}
            >
              <span
                className={cn(
                  "h-1.5 w-1.5 rounded-full",
                  backendHealthy === true
                    ? "bg-[var(--status-success)]"
                    : backendHealthy === false
                    ? "bg-[var(--status-danger)]"
                    : "bg-[var(--text-muted)]"
                )}
              />
              <span className="hidden sm:inline">
                {backendHealthy === true
                  ? t("shell.apiOnline")
                  : backendHealthy === false
                  ? t("shell.apiOffline")
                  : t("shell.apiChecking")}
              </span>
            </Badge>
          </div>
        </header>

        <div className="flex-1 flex min-h-0">
          {/* Collapsible Left Frosted Aero Sidebar */}
          {sidebarOpen ? (
            <aside className="w-60 shrink-0 border-r aero-glass-panel flex flex-col p-3 gap-4">
              <Button
                className="w-full justify-start"
                onClick={() => setCreateDialogOpen(true)}
              >
                <Plus className="h-4 w-4" />
                {t("shell.newProject")}
              </Button>

              <nav className="space-y-1" aria-label={t("shell.mainNavAria")}>
                <Link
                  href="/"
                  className={cn(
                    "flex items-center gap-2.5 px-2.5 py-2 text-sm rounded-[var(--radius-control)] transition-colors",
                    pathname === "/"
                      ? "bg-[var(--surface-elevated)] text-[var(--accent-primary)] font-semibold border border-[var(--border-subtle)] shadow-[var(--shadow-subtle)]"
                      : "text-[var(--text-secondary)] hover:bg-[var(--surface-glass-hover)] hover:text-[var(--text-primary)]"
                  )}
                >
                  <AeroProjectsIcon className="h-4 w-4 shrink-0" />
                  {t("shell.projects")}
                </Link>

                {activeProjectId ? (
                  <Link
                    href={`/project?id=${activeProjectId}`}
                    className={cn(
                      "flex items-center gap-2.5 px-2.5 py-2 text-sm rounded-[var(--radius-control)] transition-colors",
                      pathname.startsWith("/project")
                        ? "bg-[var(--surface-elevated)] text-[var(--accent-primary)] font-semibold border border-[var(--border-subtle)] shadow-[var(--shadow-subtle)]"
                        : "text-[var(--text-secondary)] hover:bg-[var(--surface-glass-hover)] hover:text-[var(--text-primary)]"
                    )}
                  >
                    <AeroWorkspaceIcon className="h-4 w-4 shrink-0" />
                    {t("shell.workspace")}
                  </Link>
                ) : null}
              </nav>

              <div className="pt-2 border-t border-[var(--border-subtle)] flex-1 min-h-0 flex flex-col">
                <p className="px-2 text-[11px] font-semibold uppercase tracking-wider text-[var(--text-muted)] mb-2">
                  {t("shell.recentWorkspaces")}
                </p>
                <div className="space-y-1 overflow-y-auto pr-1">
                  {loadingProjects ? (
                    <p className="px-2 text-xs text-[var(--text-muted)]">{t("common.loading")}</p>
                  ) : projects.length === 0 ? (
                    <p className="px-2 text-xs text-[var(--text-muted)]">
                      {t("shell.noProjectsYet")}
                    </p>
                  ) : (
                    projects.map((proj) => (
                      <Link
                        key={proj.id}
                        href={`/project?id=${proj.id}`}
                        className={cn(
                          "block px-2.5 py-1.5 rounded-[var(--radius-control)] text-xs truncate transition-colors",
                          activeProjectId === proj.id
                            ? "bg-[var(--surface-elevated)] text-[var(--accent-primary)] font-semibold border border-[var(--border-subtle)] shadow-[var(--shadow-subtle)]"
                            : "text-[var(--text-secondary)] hover:bg-[var(--surface-glass-hover)]"
                        )}
                        title={proj.title}
                      >
                        {proj.title}
                      </Link>
                    ))
                  )}
                </div>
              </div>

              {/* Pinned Sidebar Footer: Local Student Identity + Dedicated Settings Tab */}
              <div className="mt-auto pt-3 border-t border-[var(--border-subtle)] space-y-2 shrink-0">
                <Link
                  href="/settings?section=account"
                  className="flex items-center gap-2.5 px-2 py-1.5 rounded-[var(--radius-control)] hover:bg-[var(--surface-glass-hover)] transition-colors"
                >
                  <span
                    className="h-7 w-7 rounded-full text-[11px] font-bold text-white flex items-center justify-center shrink-0 border border-white/40 shadow-[var(--shadow-subtle)]"
                    style={{
                      background:
                        AVATAR_GRADIENTS[userProfile?.avatar_color || "aqua"] ||
                        AVATAR_GRADIENTS.aqua,
                    }}
                  >
                    {computeInitials(userProfile)}
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="text-xs font-semibold text-[var(--text-primary)] truncate">
                      {userProfile?.display_name || t("shell.localStudentFallback")}
                    </p>
                    <p className="text-[10px] text-[var(--text-muted)] truncate">
                      {userProfile?.institution || t("shell.localOnlyTag")}
                    </p>
                  </div>
                </Link>

                <Link
                  href="/settings"
                  className={cn(
                    "flex items-center gap-2.5 px-2.5 py-2 text-sm rounded-[var(--radius-control)] transition-colors",
                    pathname.startsWith("/settings")
                      ? "bg-[var(--surface-elevated)] text-[var(--accent-primary)] font-semibold border border-[var(--border-subtle)] shadow-[var(--shadow-subtle)]"
                      : "text-[var(--text-secondary)] hover:bg-[var(--surface-glass-hover)] hover:text-[var(--text-primary)]"
                  )}
                >
                  <AeroSettingsIcon className="h-4 w-4 shrink-0" />
                  <span>{t("shell.settings")}</span>
                </Link>
              </div>
            </aside>
          ) : null}

          <main className="flex-1 min-w-0 flex flex-col">
            {children}
          </main>
        </div>

        <ProjectDialog
          open={createDialogOpen}
          onClose={() => setCreateDialogOpen(false)}
          onSaved={handleProjectCreated}
        />
      </div>
    </WorkspaceShellContext.Provider>
  );
}
